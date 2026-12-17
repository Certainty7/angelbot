# Font licence

The site ships one family, Readex Pro, as two variable WOFF2 subsets (weight axis 400–700):

| File | Subset | Source |
|---|---|---|
| `readex-ar.woff2` | Arabic | `@fontsource-variable/readex-pro` 5.3.1, `readex-pro-arabic-wght-normal.woff2` |
| `readex-lat.woff2` | Latin | `@fontsource-variable/readex-pro` 5.3.1, `readex-pro-latin-wght-normal.woff2` |

Both files are trimmed from those sources with fontTools: the weight axis is limited to the
400–700 range the site uses (`fonttools varLib.instancer <file> wght=400:700`, then saved as
WOFF2). Every character, OpenType feature and hinting instruction of the source subset is kept, so
text sets exactly as before. This saves about 14 KB across the two files. Readex Pro
declares no Reserved Font Name, so the trimmed files keep the family name. Licensed under the SIL
Open Font License 1.1 (full text: `OFL.txt`).

```
Copyright 2019 The Readex Pro Project Authors (https://github.com/ThomasJockin/readexpro)
```
