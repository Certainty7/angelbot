# Brand sources

The Angel mark is a crisp geometric "A" split by a rose dot at its centre: the bot that asks before
it acts. Editorial Neo-Brutalism: obsidian canvas, pearl borders, dusty rose accent.

| File | Use |
| --- | --- |
| `mark.svg` | Mark on dark backgrounds (pearl legs, rose dot) |
| `mark-light.svg` | Mark on light backgrounds (ink legs, wine rose dot) |
| `favicon.svg` | Framed obsidian badge with the mark; `npm run brand` copies it to `public/favicon.svg` |
| `og.src.html` | Share card source, rendered as `og-image-en.png` and `og-image-ar.png` |

The site renders the mark inline from `src/components/Mark.astro`, so it follows the theme. Its
geometry lives in `src/lib/mark.ts`, which the hero preview shares.

## Colours

| Token | Dark | Light |
| --- | --- | --- |
| Canvas (obsidian) | `#120E10` | `#F7F1F3` |
| Surface | `#1B1418` | `#FFFFFF` |
| Text (pearl) | `#F7F1F3` | `#161013` |
| Muted copy | `#C4B3BA` | `#6B5A62` |
| Accent (rose) | `#E58EA6` | `#8C1D40` |
| Border (pearl) | `#F0DDE3` | `#161013` |
| Hard shadow | `#D97E98` | `#D97E98` |

## Type

Readex Pro (SIL Open Font License 1.1), one variable family for Arabic and Latin. See
`public/fonts/NOTICE.md`.

## Rebuild the rasters

```sh
npm run brand
```

This copies `favicon.svg` and writes the favicons, app icons and share cards into `public/`. The
180 px Apple touch icon is opaque on `#120E10`, since iOS fills transparent corners itself. The
command count on the share cards comes from `src/data/commands.json`.
