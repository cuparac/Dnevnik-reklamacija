import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'sesija.dart';
import 'zajednicko.dart';

class Okvir extends StatelessWidget {
  const Okvir({super.key, required this.naslov, required this.deca, this.razlog = ''});
  final String naslov;
  final String razlog;
  final List<Widget> deca;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(20),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 440),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Center(child: ClipRRect(borderRadius: BorderRadius.circular(18), child: Image.asset('slike/ikonica.png', width: 84))),
                  const SizedBox(height: 16),
                  Text(naslov, textAlign: TextAlign.center, textScaler: uvecanje(context, 1.2), style: Theme.of(context).textTheme.headlineSmall),
                  if (razlog.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Text(razlog, textAlign: TextAlign.center)),
                  const SizedBox(height: 20),
                  ...deca,
                ]),
              ),
            ),
          ),
        ),
      );
}

class EkranKoda extends StatefulWidget {
  const EkranKoda(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<EkranKoda> createState() => _EkranKodaState();
}

class _EkranKodaState extends State<EkranKoda> {
  final _obrazac = GlobalKey<FormState>();
  late final _adresa = TextEditingController(text: widget.sesija.api.adresa?.toString() ?? '');
  final _naziv = TextEditingController(), _kod = TextEditingController();

  @override
  void dispose() {
    for (final c in [_adresa, _naziv, _kod]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Okvir(naslov: 'Odobravanje uređaja', razlog: widget.sesija.razlog, deca: [
        Form(
          key: _obrazac,
          child: Column(children: [
            Polje('Adresa servera', _adresa, obavezno: true, vrsta: TextInputType.url, pomoc: 'Dobijate je uz kod, npr. reklamacije.firma.rs'),
            Polje('Naziv uređaja', _naziv, obavezno: true, najvise: 150, pomoc: 'Npr. „Prodavnica 1“'),
            TextFormField(
              controller: _kod,
              autocorrect: false,
              enableSuggestions: false,
              textCapitalization: TextCapitalization.characters,
              maxLength: 40,
              decoration: const InputDecoration(labelText: 'Kod *', hintText: 'XXXX-XXXX-XXXX', counterText: ''),
              validator: (v) => (v ?? '').trim().isEmpty ? 'Popunite ovo polje.' : null,
            ),
          ]),
        ),
        razmak,
        Radnja('Odobri ovaj uređaj', () async {
          if (_obrazac.currentState!.validate()) await widget.sesija.registruj(_adresa.text, _naziv.text, _kod.text);
        }),
        razmak,
        Text('Kod daje administrator, iz programa: Podešavanja → Server → „Mobilna aplikacija“.',
            textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
      ]);
}

class EkranPrijave extends StatefulWidget {
  const EkranPrijave(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<EkranPrijave> createState() => _EkranPrijaveState();
}

class _EkranPrijaveState extends State<EkranPrijave> {
  final _obrazac = GlobalKey<FormState>();
  final _ime = TextEditingController(), _lozinka = TextEditingController();
  bool _vidi = false;

  @override
  void dispose() {
    _ime.dispose();
    _lozinka.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Okvir(naslov: 'Dnevnik reklamacija', razlog: widget.sesija.razlog, deca: [
        Form(
          key: _obrazac,
          child: AutofillGroup(
            child: Column(children: [
              TextFormField(
                controller: _ime,
                autocorrect: false,
                enableSuggestions: false,
                autofillHints: const [AutofillHints.username],
                textInputAction: TextInputAction.next,
                decoration: const InputDecoration(labelText: 'Korisničko ime'),
                validator: (v) => (v ?? '').trim().isEmpty ? 'Popunite ovo polje.' : null,
              ),
              razmak,
              TextFormField(
                controller: _lozinka,
                obscureText: !_vidi,
                autofillHints: const [AutofillHints.password],
                decoration: InputDecoration(
                  labelText: 'Lozinka',
                  suffixIcon: IconButton(
                      tooltip: _vidi ? 'Sakrij lozinku' : 'Prikaži lozinku',
                      icon: Icon(_vidi ? Icons.visibility_off : Icons.visibility),
                      onPressed: () => setState(() => _vidi = !_vidi)),
                ),
                validator: (v) => (v ?? '').isEmpty ? 'Popunite ovo polje.' : null,
              ),
            ]),
          ),
        ),
        razmak,
        Radnja('Prijavi se', () async {
          if (!_obrazac.currentState!.validate()) return;
          final lozinka = _lozinka.text;
          await widget.sesija.prijavi(_ime.text, lozinka);
          _lozinka.clear();
        }),
        razmak,
        Text('Isti nalog kao u programu.', textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
      ]);
}

class EkranZakljucan extends StatefulWidget {
  const EkranZakljucan(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<EkranZakljucan> createState() => _EkranZakljucanState();
}

class _EkranZakljucanState extends State<EkranZakljucan> {
  @override
  void initState() {
    super.initState();
    // otisak se traži odmah; dugme ostaje za ponovni pokušaj
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      try {
        await widget.sesija.otkljucaj();
      } catch (_) {
        // dugme „Otključaj“ ponavlja pokušaj i ispisuje grešku
      }
    });
  }

  @override
  Widget build(BuildContext context) => Okvir(naslov: 'Zaključano', deca: [
        Radnja('Otključaj', widget.sesija.otkljucaj, ikona: Icons.lock_open),
        TextButton(onPressed: widget.sesija.odjavi, child: const Text('Prijavi se drugim nalogom')),
      ]);
}

class EkranProdavca extends StatelessWidget {
  const EkranProdavca(this.sesija, {super.key});
  final Sesija sesija;

  @override
  Widget build(BuildContext context) => Okvir(naslov: 'Ko radi?', razlog: 'Izaberite svoje ime. Upisuje se uz izmene koje napravite.', deca: [
        for (final ime in (sesija.ja!['prodavci'] as List).cast<String>())
          Radnja(ime, () => sesija.izaberiProdavca(ime), glavno: false),
        TextButton(onPressed: sesija.odjavi, child: const Text('Odjava')),
      ]);
}

/// Zatvara tastaturu pre zaključavanja, da se ne kuca u ekran koji se ne vidi.
void skloniTastaturu() => SystemChannels.textInput.invokeMethod<void>('TextInput.hide');
