# Dnevnik reklamacija

Pre svakog rada u ovom repozitorijumu (planiranje, kod, šema, zavisnosti, build, dokumentacija)
učitaj projektni skill `dnevnik-reklamacija` (`.claude/skills/dnevnik-reklamacija/SKILL.md`)
i poštuj ga. Odstupanje od dogovorene arhitekture samo uz prethodno obrazloženje i izričitu
saglasnost vlasnika proizvoda (pravilo 0 u skillu).

Komunikacija sa vlasnikom: srpski, latinica.

Komande: `uv sync`, `uv run pytest`, `uv run dnevnik-reklamacija --smoke-test`,
`uv run python installers/pyinstaller/build_portable.py`.

Pre slanja svake izmene **obavezno** probati novi server sa starijim programima (računari se ne nadograde uvek na vreme):
`uv run pytest -s tests/server/test_old_clients.py`. Test sam vadi ranije izmene iz istorije repozitorijuma. Kada se doda
nova radnja koju program poziva na serveru, dopuniti `tests/server/old_client.py`.
