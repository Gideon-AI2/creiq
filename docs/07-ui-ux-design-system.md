# 07. UI/UX Design System

## Principles
1. The map is the workspace; panels support it.
2. Every number shows what it is: published value or estimate, with margin of error and source.
3. Missing data is shown as missing (`n/a`, a grey "No data" class), never as zero.
4. Controls are standard HTML elements with labels, so they work with a keyboard and a screen reader.

## Layout
| Region | Width | Purpose |
| --- | --- | --- |
| Top bar | full, 48 px | Product name, current market, navigation |
| Controls panel | 320 px, left | Search, trade-area tool, boundaries, layers, legends |
| Map | remaining | Basemap, choropleth, parcels, businesses, trade-area outline |
| Results panel | 360 px, right | Appears with a trade-area result; closable |

Below 900 px the panels stack above and below the map.

## Tokens (`frontend/app/globals.css`)
| Token | Value | Use |
| --- | --- | --- |
| `--ink` | `#16202e` | Text, top bar |
| `--muted` | `#5f6b7a` | Secondary text, notes |
| `--accent` | `#1f4e8c` | Links, selected segment |
| `--line` | `#dfe4ea` | Dividers |
| `--surface` / `--bg` | `#ffffff` / `#f4f6f8` | Panels / page |

Type: system UI stack, 14 px base, 12 px notes, 20 px headline figures with tabular numerals.

## Map encoding (`frontend/lib/mapLayers.ts`)
| Layer | Encoding |
| --- | --- |
| Choropleth | 5-class sequential blue (ColorBrewer Blues), quantile breaks, grey for no data |
| Businesses | Circles coloured by category group, white stroke, radius grows with zoom |
| Parcels | Sand fill, red when flagged vacant, zoom 15 and above only |
| Trade area | Red outline with light orange fill |

Sequential blue is used for magnitudes; the categorical palette is used only for business groups.

## Status language
| Element | Rule |
| --- | --- |
| Confidence badge | green high, amber medium, red low; always with the word, never colour alone |
| Access badge | green public, red licensed, amber proprietary |
| License | "license unverified" appears wherever unverified data is shown |
| Estimates | The word "Estimate" and the margin of error, or "no published MOE" |

## Interaction
- Radius tool: click the map; the area is drawn and summarized.
- Boundary tool: click a boundary to summarize it.
- Clicking a business or parcel opens a popup with its attributes and source.
- Search lists matching places, addresses and businesses; choosing a place also summarizes it.

## Not yet designed
Polygon drawing, comparison of two areas, report layout, saved research, dark theme, a formal
accessibility audit. Map canvas content is not accessible to screen readers; the results panel
is the accessible equivalent.
