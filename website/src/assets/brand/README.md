# Brand sources

The Angel mark is a ring of warm light over a geometric "A": the bot that asks before it acts.

| File | Use |
| --- | --- |
| `mark.svg` | Mark on dark backgrounds (gold halo, light letter) |
| `mark-light.svg` | Mark on light backgrounds |
| `favicon.svg` | Mark on the dark tile; `npm run brand` copies it to `public/favicon.svg` |
| `og.src.html` | Share card source, rendered as `og-image-en.png` and `og-image-ar.png` |

The site renders the mark inline from `src/components/Mark.astro`, so it follows the theme. Its
geometry lives in `src/lib/mark.ts`, which the hero preview shares.

## Colours

| Token | Dark | Light |
| --- | --- | --- |
| Background | `#08090E` | `#F7F6F1` |
| Text | `#EEF0F6` | `#12131A` |
| Halo (gold) | `#F4C463` | `#E7B647` |
| Dawn (indigo) | `#8E94FF` | `#4A50D8` |

## Type

Readex Pro (SIL Open Font License 1.1), one variable family for Arabic and Latin. See
`public/fonts/NOTICE.md`.

## Rebuild the rasters

```sh
npm run brand
```

This copies `favicon.svg` and writes the favicons, app icons and share cards into `public/`. The
180 px Apple touch icon is opaque on `#08090E`, since iOS fills transparent corners itself. The command count on the share
cards comes from `src/data/commands.json`.
