# Fuentes oficiales y nivel de verificación

Niveles:
- **A** contrastada con la checklist oficial del editor (ids/números y jugadores).
- **B** recuento contrastado con fuentes públicas independientes y coincidentes (no oficial del editor).
- **C** solo consistencia interna (fragmento APK 1.27 ↔ catálogo anterior); sin fuente externa.
- **D** discrepancia o dato sin verificar.

Contraste realizado el 2026-12-23 con búsqueda web; no se descargó ningún archivo al repositorio. «Verificado» nunca significa probado en un dispositivo.

## Las 20 colecciones

| Colección (id) | Cartas+pendientes | Nivel | Fuente y resultado |
|---|---|---|---|
| Adrenalyn XL 2020/21 (`panini-adrenalyn-laliga-2021`) | 598 + 85 | C | Sin checklist oficial abierta localizada. Los 85 pendientes son «Carta N» del catálogo anterior |
| Megacracks 2020/21 (`…-2021`) | 533 + 47 | C | Ídem |
| Megacracks 2021/22 (`…-2122`) | 549 + 54 | C | Ídem |
| Megacracks 2022/23 (`…-2223`) | 643 + 152 | C | Ídem |
| Megacracks 2023/24 (`…-2324`) | 677 + 165 | C | Ídem |
| Megacracks 2024/25 (`…-2425`) | 675 + 181 | C | TCDb muestra fichas BIS en 2024/25, coherente; sin contraste del recuento |
| Megacracks 2025/26 (`…-2526`) | 692 + 0 | A parcial / D | PDF oficial Panini 3.ª ed.: **86 de 92 BIS confirmadas** (85 exactas + 1 errata «Ahien/Aihen Muñoz»). 6 «Last Moment» **sin verificar** |
| Megacracks 2026/27 (`…-2627`) | 716 + 422 | B / D | Series Power cuadran con listados de terceros y cifras de lanzamiento de Panini; **PDF oficial 3.ª ed. no abierto**: sin verificar |
| Pokémon · Megaevolución (`pokemon-mega-evolution-2025`) | 188 | B | 188: Bulbapedia, Dittobase |
| Pokémon · Equilibrio Perfecto (`…-perfect-balance-2026`) | 124 | B | 124 (Perfect Order): Bulbapedia |
| Pokémon · Oscuridad Absoluta (`…-pitch-black-2026`) | 120 | B | 120: guía de prensa citada por terceros (no se consultó la original) |
| Pokémon · 151 (`pokemon-sv-151-2023`) | 207 | B | 207: Bulbapedia, pokemoncard.io, PokéBeach |
| Pokémon · Fulgor Negro (`…-black-bolt-2025`) | 172 | B | 172: Bulbapedia |
| Pokémon · Rivales Predestinados (`…-destined-rivals-2025`) | 244 | B | 244: Bulbapedia, PokéBeach |
| Pokémon · Juntos de Aventuras (`…-journey-together-2025`) | 190 | B | 190: Bulbapedia, Dittobase |
| Pokémon · Llamas Obsidianas (`…-obsidian-flames-2023`) | 230 | B | 230: Bulbapedia, Dittobase |
| Pokémon · Destinos de Paldea (`…-paldean-fates-2024`) | 245 | B | 245: Dittobase |
| Pokémon · Evoluciones Prismáticas (`…-prismatic-2025`) | 180 | B | 180: Bulbapedia |
| Pokémon · Fuerzas Temporales (`…-temporal-forces-2024`) | 218 | B | 218: Dittobase |
| Pokémon · Llama Blanca (`…-white-flare-2025`) | 173 | B | 173: Bulbapedia |

Los nombres de colección conservan los de `catalogo.json` (p. ej. «Rayo Negro»/«Fulgor Blanco»); el fragmento usa otros («Fulgor Negro»/«Llama Blanca»). No se unifican.

## Los 92 sets `pokemon-tcgdex-*`
Nivel **C**: 11.973 cartas, fuente TCGdex (endpoint español), `card_count` = cartas del fragmento e ids únicos en los 92, sin solapes con las 12 colecciones anteriores.
No se contrastó ningún set con una fuente externa independiente. 5 sets promocionales declaran más cartas de las listadas (smp 248/240, svp 225/216, swshp 307/301, tk-sm-l 30/18, tk-sm-r 30/19): nivel **D** para esos 5. Inventario completo en `inventario_92_pokemon_tcgdex.csv`.

## Enlaces
- [PDF oficial Megacracks 2025/26, 3.ª ed.](https://www.panini.es/media/paniniFiles/Checklist_MGK_2025-26-3a-ed-4.pdf)
- [Panini: Megacracks (enlace a la checklist 3.ª ed. 2026/27)](https://www.panini.es/shp_esp_es/cromos-coleccionables/futbol/la-liga/megacracks.html)
- [Panini: Megapack 2026/27](https://www.panini.es/shp_esp_es/megacracks-2026-27-megapack-3-blisters-colecci-n-oficial-panini-bundle005519kbe6w-3s-es01.html)
- [De Cromos con JR: listado por ediciones 2026/27](https://www.decromosconjr.es/panini-megacracks-2026-27-listado-ediciones/) · [listado general](https://www.decromosconjr.es/megacracks-2026-27-listado/)
- [Cromolista: 3.ª edición](https://cromolista.com/coleccion/megacracks-2026-27/edicion/3) · [Davileti9](https://davileti9.com/megacracks-2026-27/)
- [TCDb Megacracks 2025/26](https://www.tcdb.com/Checklist.cfm/sid/541690/2025-26-PaniniMegacracks) · [TCDb 2024/25](https://www.tcdb.com/Checklist.cfm/sid/448471/2024-25-PaniniMegacracks)
- [Bulbapedia 151](https://bulbapedia.bulbagarden.net/wiki/Pok%c3%a9mon_Card_151_(TCG)) · [Dittobase](https://www.dittobase.com/tcg/sets) · [PokéBeach Destined Rivals](https://pokebeach.com/2025/05/destined-rivals-set-guide-full-card-list-products-store-promos-and-more)
