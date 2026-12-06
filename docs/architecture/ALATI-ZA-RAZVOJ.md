# Procena Claude Code dodataka (06.12.2026)

Izvor: Anthropic Directory (katalog pluginova) + izvorni kod na GitHub-u.

| Dodatak | Poreklo / nivo | Održavanje | Šta pokreće i koje dozvole | Rizici | Preporuka |
|---|---|---|---|---|---|
| **pyright-lsp** 1.0.0 | Anthropic (`anthropics/claude-plugins-official`) | repo aktivan (poslednja izmena 06.12.2026) | Samo LSP: pokreće lokalni `pyright-langserver --stdio`. Nema hookova, mreže ni MCP-a | Zahteva Pyright (Node.js). Rešenje bez globalnog Node-a: `pyright[nodejs]` sa PyPI | **Instalirati** |
| **Security Guidance** 2.0.23 | Anthropic (autor: zaposleni u Anthropic-u) | aktivan (izmena 05.12.2026) | 4 hooka (SessionStart, UserPromptSubmit, PostToolUse, Stop). Pri prvoj sesiji pip-om instalira Agent SDK u `~/.claude/security/`. Regex upozorenja pri izmeni fajlova; LLM pregled diff-a na kraju svakog odgovora; agentski pregled pri `git commit`/`push` | Diff i delovi koda idu na `api.anthropic.com` (isto odredište kao sam Claude Code, nema novog trećeg lica). **Dodatni trošak**: podrazumevano najnoviji Opus pri svakom završetku odgovora i commit-u. Fokus na web ranjivosti, ali pokriva tajne u kodu, SQL injection, path traversal i nebezbednu deserijalizaciju, što je relevantno | **Ne instalirati** (odluka vlasnika 06.12.2026: bez nepotrebnog troška). Bezbednosni pregled po potrebi: ugrađeni `/security-review` |
| **code-review** 1.0.1 (Anthropic) | Anthropic | aktivan | Komanda koja pokreće 4 agenta nad **GitHub pull request-om** (`gh`) | Repozitorijum nema GitHub remote; ugrađeni `/code-review` i `/security-review` već postoje u ovoj sesiji | **Ne instalirati** – suvišno |
| "Code Review" (16urls) | zajednica | 1 verzija | Skill | Nepoznat autor | **Ne instalirati** |
| **Superpowers** 7.0.2 | partner (Jesse Vincent / obra), MIT | vrlo aktivan (izmena 28.11.2026, ~334k zvezdica) | 15 skillova + SessionStart hook koji samo čita sopstveni SKILL.md i ubacuje ga u kontekst | Nizak bezbednosni rizik. Nameće sopstveni tok rada (brainstorming, planovi, git worktree, sub-agenti) koji se preklapa sa faznim pravilima projekta i povećava potrošnju. Ključne prakse (TDD, provera pre završetka, sistematsko debagovanje) već su u projektnom skillu | **Ne sada** – opciono kasnije |
| Ostale "Superpowers" varijante (ZSL, beads, Decibel, ux) | zajednica | — | skillovi + hookovi | Neprovereni autori | **Ne instalirati** |
| **Context7** | partner (Upstash), MIT; konektuje se na `https://mcp.context7.com/mcp` | aktivan | Udaljeni MCP server, zahteva prijavu na Context7 | Upiti (nazivi biblioteka, pitanja, moguće delovi koda) idu spoljnom servisu; dokumentacija koja dolazi spolja može sadržati ubačena uputstva (prompt injection). Projekat traži da se podaci ne šalju napolje bez potrebe | **Ne instalirati sada**; zvaničnu dokumentaciju (wxPython, SQLAlchemy) mogu da čitam direktno kad zatreba |

## Predlog instalacije
1. `pyright-lsp` (plugin) + Pyright: `pyright[nodejs]==1.1.414` u `dev` grupu (`pyproject.toml`,
   koristi se i u CI-ju za proveru tipova) i kao alat `uv tool install "pyright[nodejs]==1.1.414"`
   da bi `pyright-langserver` bio na PATH-u (potrebno dodati `~/.local/bin` u PATH).

Security Guidance se ne instalira zbog dodatnog troška. Pyright radi lokalno i ne povećava trošak.
