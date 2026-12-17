# Scoring settings live in the database; the formula stays in code

The weights that score an asado (how much "Gas", "Disco" or "Comensal" is worth), the list of options for each scored variable, each Tipo de Carne's emoji and whether it opens the cut picker used to be Python dictionaries in `config.py`. Changing one meant editing code and deploying. They now live in the site-wide `accounts.db` (table `categorias`), and **Staff** change them from the **Backoffice** at `/backoffice`. Every change goes through a review page that shows old → new, and is written to a change log (`ajustes_registro`). The values are **global**: every group scores with the same ones.

The **formula** itself (`config.py`'s `FORMULA`) did not move. It runs through `eval()`, which is safe only because a developer writes it in code. A formula typed into a web page would be code typed into a web page.

## Considered Options

- **Keep everything in `config.py`.** It's simple, but every weight change needs a developer, a commit and a deploy. The owner wanted to tune weights themselves.
- **Keep `config.py` as "factory defaults" next to the database.** Rejected: two copies is a trap. Someone edits `config.py`, nothing changes, and nobody knows why. The starting values are kept once, as history, in `migrate_add_backoffice.py`.
- **A separate `settings.db` file.** It has a cleaner name, but it's one more file to back up, download and keep in step. `accounts.db` is already site-wide, opened on every request and backed up.
- **Per-group settings.** Not wanted yet. Per-group weights would have to freeze at save time like today's, and the formula would still stay in code.
- **An editable formula with a safe expression parser.** It's possible, but it adds real complexity for something that changes about once a year. Not needed while only the weights change.

## Consequences

- **History never moves.** Every asado already freezes the weights it was saved with, so a change in the backoffice applies from the next save onwards. Planned asados pick it up when they're next saved, which includes being confirmed.
- **Options are retired, never deleted.** The option names are the exact text stored in every group's asados, so deleting or renaming one would orphan those asados. A retired option disappears from the forms for new asados. Old asados keep showing it and can still be saved with it, at its last weight. Renaming is a later feature.
- **Each environment has its own settings.** The PC and PythonAnywhere each have their own `accounts.db`. Real changes are made on the live site, and downloading the live `accounts.db` brings its settings along.
- **Staff is site-wide and granted only from the terminal** (`manage_groups.py staff`). No web page can grant it. A staff account may have no group and then logs straight into the backoffice. For everyone else every `/backoffice` address answers 404.
- **The first migration that targets `accounts.db` rather than the group files.** `migrate_add_backoffice.py` declares `TARGET = "accounts"`, so the smoke test's real-copy run knows where to aim it.
