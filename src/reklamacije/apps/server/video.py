# pyright: reportMissingImports=false
"""Video snimci na serveru (ADR-061): prijem u delovima, kompresija u pozadini i puštanje.

Snimak stiže u delovima u folder ``snimci`` (može da se nastavi posle prekida), pa ga ``ffmpeg`` smanjuje, jedan po jedan.
Tek gotov snimak postaje prilog reklamacije; original se tada briše. Bez ``ffmpeg``-a (server na Windows-u) i kada
kompresija ne uspe, čuva se original. Stanje je u fajlu ``<id>.json`` pored snimka, pa obrada preživi ponovno pokretanje.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePath
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from reklamacije.core.complaints.video import KIND, PART, video_type
from reklamacije.core.errors import DomainError, NotFound, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext, Role
from reklamacije.core.services.base import Clock
from reklamacije.core.services.complaints import AttachmentInput, ComplaintService
from reklamacije.core.services.settings import VIDEO_HEIGHT_KEY, SettingsService
from reklamacije.infrastructure.database.attachments import MAX_BLOB, AttachmentStore
from reklamacije.infrastructure.diagnostics import SERVER_RESERVE
from reklamacije.infrastructure.server_db.store import request_context

log = logging.getLogger("reklamacije.server")
UNFINISHED = timedelta(hours=24)      # koliko dugo prekinuto slanje može da se nastavi
FAILED = timedelta(days=14)           # koliko dugo se uz reklamaciju vidi da snimak nije sačuvan
ATTEMPTS = 3
RETRY = 60.0                          # sekundi do ponovnog pokušaja posle greške baze ili diska
TIME_LIMIT = 12 * 3600
BITRATE = {1080: 4000, 720: 2000}     # najveći protok slike, kbit/s – od njega zavisi najveća veličina
STREAM_PART = 4 * 1024 * 1024
FOR_OLD_PROGRAM = "Ovaj snimak može da se otvori u novijoj verziji programa ili u pregledaču.".encode()
NOT_VIDEO = "Fajl nije video snimak koji program prima (MP4, MOV, 3GP ili WEBM)."
NO_SPACE = "Na serveru nema dovoljno slobodnog prostora za ovaj snimak. Javite administratoru."
NOT_SAVED = "Snimak nije sačuvan zbog greške na serveru. Pošaljite ga ponovo."
TOO_LONG = "Snimak nije sačuvan: i posle kompresije je veći od 2 GB. Podelite ga na kraće snimke."
SENDING, WAITING, ERROR = "slanje", "ceka", "greska"


@dataclass(frozen=True)
class Job:
    id: str
    firma: str
    korisnik: str
    reklamacija: str
    naziv: str        # bez nastavka – nastavak se određuje po sadržaju
    fajl: str         # naziv na uređaju, za nastavak prekinutog slanja
    velicina: int
    stanje: str
    vreme: str
    veb: bool
    pokusaja: int = 0
    greska: str = ""


def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def command(tool: str, source: Path, target: Path, height: int, kind: str) -> list[str]:
    """Najviše 1920×1080 (ili 1280×720), uspravan snimak ostaje uspravan, manji se ne uvećava. Mesto, vreme, uređaj i
    ostali podaci o snimanju se prenose (ADR-062). Vrsta fajla je zadata, da se sadržaj ne bi tumačio kao spisak drugih fajlova."""
    long = height * 16 // 9
    fit = f"trunc(iw*min(1,min({long}/max(iw,ih),{height}/min(iw,ih)))/2)*2"
    rate = BITRATE[height]
    threads = max(1, (os.cpu_count() or 2) - 1)  # jedno jezgro ostaje za rad programa
    return [tool, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-protocol_whitelist", "file",
            "-f", "matroska" if kind == "video/webm" else "mov", "-i", str(source),
            "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn", "-map_metadata", "0", "-map_chapters", "-1",
            "-vf", f"scale=w='{fit}':h='{fit.replace('iw*', 'ih*', 1)}',format=yuv420p", "-fpsmax", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-maxrate", f"{rate}k", "-bufsize", f"{2 * rate}k",
            "-threads", str(threads), "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-movflags", "+faststart+use_metadata_tags",
            "-f", "mp4", str(target)]


class VideoJobs:
    def __init__(self, folder: Path | None, clock: Clock, complaints: ComplaintService, settings: SettingsService,
                 store: AttachmentStore) -> None:
        self._folder, self.clock = folder, clock
        self.complaints, self.settings, self.store = complaints, settings, store
        self._lock = threading.RLock()
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        if folder is not None and folder.is_dir():
            for old in folder.glob("*.izlaz"):  # prekinuta kompresija počinje iznova
                old.unlink(missing_ok=True)
            self._wake()

    # ---------------------------------------------------------------- fajlovi
    @property
    def folder(self) -> Path:
        if self._folder is None:
            self._folder = Path(tempfile.mkdtemp(prefix="dnevnik-snimci-"))
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return self._folder

    def free_space(self, ctx: AuthContext) -> int | None:
        """Slobodno na disku servera – samo za administratora firme; ``None`` – nije poznato."""
        if not ctx.can(Action.MANAGE_ORG):
            return None
        try:
            return shutil.disk_usage(self.folder).free
        except OSError:
            return None

    def raw(self, job: Job) -> Path:
        return self.folder / f"{job.id}.snimak"

    def _save(self, job: Job) -> Job:
        tmp = self.folder / f"{job.id}.tmp"
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(asdict(job), f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.folder / f"{job.id}.json")
        return job

    def _drop(self, job: Job) -> None:
        self.raw(job).unlink(missing_ok=True)
        (self.folder / f"{job.id}.json").unlink(missing_ok=True)

    def _jobs(self) -> list[Job]:
        """Svi poslovi, najstariji prvi; istekli se usput brišu."""
        if self._folder is None or not self._folder.is_dir():
            return []
        out = []
        with self._lock:
            for path in self._folder.glob("*.json"):
                try:
                    job = Job(**json.loads(path.read_text(encoding="utf-8")))
                    age = self.clock() - datetime.fromisoformat(job.vreme)
                except (OSError, ValueError, TypeError):
                    log.error("Neispravan zapis o snimku: %s", path.name)
                    continue
                if (job.stanje == SENDING and age > UNFINISHED) or (job.stanje == ERROR and age > FAILED):
                    self._drop(job)
                else:
                    out.append(job)
        return sorted(out, key=lambda j: j.vreme)

    def _received(self, job: Job) -> int:
        try:
            return self.raw(job).stat().st_size
        except OSError:
            return 0

    # ---------------------------------------------------------------- prijem
    def start(self, ctx: AuthContext, cid: uuid.UUID, name: str, size: int, phone: bool) -> tuple[Job, int]:
        """Nov snimak, ili nastavak istog fajla koji isti korisnik nije stigao da pošalje do kraja."""
        with request_context(ctx.tenant_id, ctx.user_id):
            self.complaints.check_can_attach(ctx, cid)
        with self._lock:
            jobs = [j for j in self._jobs() if j.stanje == SENDING]
            for j in jobs:
                if (j.reklamacija, j.korisnik, j.fajl, j.velicina) == (str(cid), str(ctx.user_id), name, size):
                    return j, self._received(j)
            if ffmpeg() is None and size > MAX_BLOB:
                raise ValidationError("Snimak je veći od 2 GB, a ovaj server ne može da ga smanji. Snimite kraći snimak.")
            expected = sum(j.velicina - self._received(j) for j in jobs)
            if shutil.disk_usage(self.folder).free < size + expected + SERVER_RESERVE:
                raise ValidationError(NO_SPACE)
            now = self.clock()
            stem = f"snimak-{_local(now):%Y%m%d-%H%M%S}" if phone else PurePath(name).stem[:200].strip() or "snimak"
            job = self._save(Job(uuid.uuid4().hex, str(ctx.tenant_id), str(ctx.user_id), str(cid), stem, name,
                                 size, SENDING, now.astimezone(UTC).isoformat(), phone))
            self.raw(job).touch(mode=0o600)
            return job, 0

    def _own(self, ctx: AuthContext, job_id: str) -> Job:
        job = next((j for j in self._jobs() if j.id == job_id), None)
        if job is None or (job.firma, job.korisnik) != (str(ctx.tenant_id), str(ctx.user_id)):
            raise NotFound("Slanje snimka nije pronađeno ili je isteklo. Pošaljite snimak ponovo.")
        return job

    def append(self, ctx: AuthContext, job_id: str, offset: int, data: bytes) -> int:
        """Vraća koliko je primljeno. Deo koji ne počinje tu gde se stalo ne upisuje se – program nastavlja od odgovora."""
        with self._lock:
            job = self._own(ctx, job_id)
            have = self._received(job)
            if job.stanje != SENDING or offset != have:
                return have
            if not data or len(data) > PART or have + len(data) > job.velicina:
                raise ValidationError("Neispravan deo snimka.")
            if offset == 0 and video_type(data) is None:
                self._drop(job)
                raise ValidationError(NOT_VIDEO)
            try:
                with self.raw(job).open("r+b") as f:
                    f.seek(offset)
                    f.write(data)
            except OSError as exc:  # deo upisan do pola se poništava, da se slanje nastavi od ispravnog mesta
                os.truncate(self.raw(job), offset)
                raise ValidationError(NO_SPACE) from exc
            return have + len(data)

    def finish(self, ctx: AuthContext, job_id: str) -> None:
        with self._lock:
            job = self._own(ctx, job_id)
            if job.stanje != SENDING:  # odgovor na prvi „kraj“ se izgubio
                return
            if self._received(job) != job.velicina:
                raise ValidationError("Snimak nije stigao ceo – pokušajte ponovo.")
            self._save(replace(job, stanje=WAITING))
        self._wake()

    def cancel(self, ctx: AuthContext, job_id: str) -> None:
        """Odustajanje od slanja ili sklanjanje poruke o grešci. Snimak u obradi se ne prekida."""
        with self._lock:
            job = self._own(ctx, job_id)
            if job.stanje != WAITING:
                self._drop(job)

    def pending(self, ctx: AuthContext, cid: uuid.UUID) -> list[dict[str, Any]]:
        """Poslati snimci koji još nisu među prilozima. Pravo na pregled reklamacije proverava pozivalac."""
        return [{"id": j.id, "naziv": j.naziv, "greska": j.greska, "moj": j.korisnik == str(ctx.user_id)}
                for j in self._jobs()
                if j.stanje != SENDING and (j.firma, j.reklamacija) == (str(ctx.tenant_id), str(cid))]

    # ---------------------------------------------------------------- obrada
    def _wake(self) -> None:
        with self._lock:
            if (self._worker is None or not self._worker.is_alive()) and any(j.stanje == WAITING for j in self._jobs()):
                self._worker = threading.Thread(target=self._work, name="snimci", daemon=True)
                self._worker.start()

    def _work(self) -> None:
        while not self._stop.is_set():
            try:
                if not self._next():
                    return
            except OSError as exc:  # pun disk: ni zapis o snimku ne može da se upiše; obrada se nastavlja kad bude mesta
                log.error("Zapis o snimku nije upisan: %s", type(exc).__name__)
                self._stop.wait(RETRY)

    def _next(self) -> bool:
        """Obradi sledeći snimak; ``False`` – nema ih više."""
        with self._lock:
            job = next((j for j in self._jobs() if j.stanje == WAITING), None)
            if job is None:
                self._worker = None  # pod istom bravom kao i _wake – nov snimak ne može da ostane bez obrade
                return False
            job = self._save(replace(job, pokusaja=job.pokusaja + 1))
        try:
            self._process(job)
        except DomainError as exc:  # reklamacija je u međuvremenu obrisana (brisanje probnih)
            log.warning("Snimak nije dodat uz reklamaciju: %s", type(exc).__name__)
            self._drop(job)
        except Exception as exc:  # noqa: BLE001 – baza ili disk; bez poruke greške u zapisima
            log.error("Obrada snimka nije uspela (%d. pokušaj): %s", job.pokusaja, type(exc).__name__)
            if job.pokusaja >= ATTEMPTS:
                self._fail(job, NOT_SAVED)
            else:
                self._stop.wait(RETRY)
        return True

    def _fail(self, job: Job, message: str) -> None:
        with self._lock:
            self._save(replace(job, stanje=ERROR, greska=message, vreme=self.clock().astimezone(UTC).isoformat()))
            self.raw(job).unlink(missing_ok=True)

    def _process(self, job: Job) -> None:
        # prava su proverena pri slanju; dok obrada traje korisnik može da se odjavi, a reklamacija da se završi
        ctx = AuthContext(user_id=uuid.UUID(job.korisnik), tenant_id=uuid.UUID(job.firma), role=Role.TENANT_ADMIN)
        source, target = self.raw(job), self.folder / f"{job.id}.izlaz"
        with source.open("rb") as f:
            kind = video_type(f.read(64))
        if kind is None:
            return self._fail(job, NOT_VIDEO)
        details: dict[str, Any] = {"original": job.velicina} | ({"veb": True} if job.veb else {})
        try:
            # treći pokušaj ide bez kompresije: možda baš ona obara server
            with request_context(ctx.tenant_id, ctx.user_id):
                height = self.settings.get_int(VIDEO_HEIGHT_KEY)
            if job.pokusaja < ATTEMPTS and self._compress(source, target, height, kind[0]):
                source, kind = target, ("video/mp4", ".mp4")
                details["visina"] = height
            if source.stat().st_size > MAX_BLOB:
                return self._fail(job, TOO_LONG)
            blob_id = uuid.uuid7()
            stored = self.store.put_file(blob_id, source)
            try:
                with request_context(ctx.tenant_id, ctx.user_id):
                    self.complaints.add_stored_attachment(
                        ctx, uuid.UUID(job.reklamacija), AttachmentInput(job.naziv + kind[1], b"", KIND, kind[0]), stored, details)
            except Exception:
                self.store.delete(blob_id)
                raise
        finally:
            target.unlink(missing_ok=True)
        self._drop(job)

    def _compress(self, source: Path, target: Path, height: int, kind: str) -> bool:
        tool = ffmpeg()
        if tool is None:
            return False
        nice = [n, "-n", "10"] if (n := shutil.which("nice")) else []  # rad programa ima prednost
        try:
            r = subprocess.run([*nice, *command(tool, source, target, height, kind)], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIME_LIMIT, check=False)
            with target.open("rb") as f:
                good = r.returncode == 0 and video_type(f.read(64)) is not None
        except (OSError, subprocess.TimeoutExpired):
            good = False
        if not good:
            log.warning("Snimak nije mogao da se smanji – čuva se original")
        return good

    def wait_idle(self, timeout: float = 60.0) -> None:
        """Za testove: sačekaj kraj obrade."""
        worker = self._worker
        if worker is not None:
            worker.join(timeout)


def _local(value: datetime) -> datetime:
    from reklamacije.apps.server.phone import _local as local

    return local(value)


# ---------------------------------------------------------------------- puštanje
def stream(store: AttachmentStore, blob_id: uuid.UUID, size: int, kind: str, name: str, asked: str) -> Response:
    """Snimak ceo ili u traženom delu – iPhone ga bez delova uopšte ne pušta, a drugde bez njih nema premotavanja.
    Deo ima najviše ``STREAM_PART``; pregledač sledeći traži sam."""
    headers = {"Accept-Ranges": "bytes", "Content-Disposition": f"inline; filename*=UTF-8''{quote(name, safe='')}",
               "Content-Security-Policy": "default-src 'none'; media-src 'self'; frame-ancestors 'none'; sandbox"}
    m = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", asked.strip())
    if m is None or not (m[1] or m[2]):
        content: Iterator[bytes] = store.read(blob_id)
        return StreamingResponse(content, media_type=kind, headers=headers | {"Content-Length": str(size)})
    start, end = (int(m[1]), min(int(m[2] or size - 1), size - 1)) if m[1] else (max(0, size - int(m[2])), size - 1)
    if start >= size or start > end:
        return Response(status_code=416, headers=headers | {"Content-Range": f"bytes */{size}"})
    end = min(end, start + STREAM_PART - 1)
    return Response(b"".join(store.read(blob_id, start, end - start + 1)), status_code=206, media_type=kind,
                    headers=headers | {"Content-Range": f"bytes {start}-{end}/{size}"})


# ---------------------------------------------------------------------- adrese (iste za program i pregledač)
class NovSnimak(BaseModel):
    naziv: str = Field(max_length=255)
    velicina: int = Field(gt=0, lt=2 ** 40)


def add_routes(router: APIRouter, videos: VideoJobs, user: Callable[..., AuthContext], *, phone: bool) -> None:
    @router.post("/reklamacije/{cid}/snimak")
    def nov_snimak(cid: uuid.UUID, z: NovSnimak, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        job, received = videos.start(ctx, cid, z.naziv, z.velicina, phone)
        return {"id": job.id, "deo": PART, "primljeno": received}

    @router.post("/snimci/{job_id}/deo")
    async def deo_snimka(job_id: str, od: int, request: Request, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, int]:
        data = await request.body()
        return {"primljeno": await run_in_threadpool(videos.append, ctx, job_id, od, data)}

    @router.post("/snimci/{job_id}/kraj")
    def kraj_snimka(job_id: str, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        videos.finish(ctx, job_id)
        return {"ok": True}

    @router.post("/snimci/{job_id}/odustani")
    def odustani(job_id: str, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        videos.cancel(ctx, job_id)
        return {"ok": True}

    if not phone:  # telefon to dobija uz reklamaciju
        @router.get("/reklamacije/{cid}/snimci")
        def snimci(cid: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> list[dict[str, Any]]:
            with request_context(ctx.tenant_id, ctx.user_id):
                videos.complaints.get(ctx, cid)  # pravo na pregled
            return videos.pending(ctx, cid)
