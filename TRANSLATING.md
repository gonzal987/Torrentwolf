# Translating Torrentwolf

Torrentwolf's original texts are written in **Spanish**. Every other language is a single JSON file in the [`idiomas/`](idiomas) folder. No code changes are needed.

## Add a language in 5 steps

1. Copy `idiomas/en.json` to `idiomas/<code>.json`, where `<code>` is the two-letter language code (`fr`, `de`, `pt`, `it`, `ja`…).
2. Open it in any text editor (use **UTF-8**).
3. Change `"nombre"` to the language's name written in that language (it is what the language selector shows), e.g. `"Français"`.
4. Translate the **values** of `"textos"` (the right-hand side). **Never change the keys** (the left-hand side, in Spanish): they are matched exactly against the program's texts.
5. Translate `"meses"` (the 12 abbreviated month names, used for movie dates).

Start the program → *Settings → Appearance and language* → pick your language. The change is applied immediately.

## The file format

```json
{
  "nombre": "Français",
  "textos":   { "Ajustes": "Paramètres" },
  "patrones": [ ["^Fuentes (\\d+)$", "Sources \\1"] ],
  "meses":    ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
}
```

- **`textos`** – exact text → translation. Line breaks (`\n`) and punctuation must be kept. A `{}` is a placeholder where the program inserts a number or a name (for example `"{} resultados": "{} results"`): keep every `{}` in the same order (you may use fewer if your language needs it, e.g. to drop a plural ending).
- **`patrones`** – optional, for advanced cases that `{}` cannot express. Each entry is `[regular expression, replacement]`; captured groups are written `\\1`, `\\2`… in the replacement (backslashes are doubled in JSON).
- Texts that are not translated simply stay in Spanish, so a partial translation is fine.

## Finding texts you have not translated yet

Run the program with this environment variable; when it exits it writes the list of texts that it displayed without translation:

```bash
# Windows (cmd)
set TORRENTWOLF_I18N_REGISTRO=missing.json
set TORRENTWOLF_IDIOMA=fr
python main.py
```

Open the program, visit every section, close it, and read `missing.json`.

## Check your file

```bash
python tests/test_idiomas.py
```

It validates every JSON file in `idiomas/` (structure, regular expressions, 12 months).

## Contributing a translation

Open a Pull Request that adds `idiomas/<code>.json` (and, if you like, add yourself to the credits). Please keep the file valid UTF-8 and run the check above first.
