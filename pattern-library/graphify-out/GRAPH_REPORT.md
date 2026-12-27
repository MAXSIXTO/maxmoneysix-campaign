# Graph Report - .  (2026-09-02)

## Corpus Check
- 1 files · ~2,154 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 37 nodes · 56 edges · 9 communities (6 shown, 3 thin omitted)
- Extraction: 86% EXTRACTED · 14% INFERRED · 0% AMBIGUOUS · INFERRED: 8 edges (avg confidence: 0.94)
- Token cost: 95,000 input · 8,277 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Tyla Episode Core & Sponsors|Tyla Episode Core & Sponsors]]
- [[_COMMUNITY_Eilish Episode Core & Unique Hooks|Eilish Episode Core & Unique Hooks]]
- [[_COMMUNITY_Delayed-Payoff Pattern (cross-video)|Delayed-Payoff Pattern (cross-video)]]
- [[_COMMUNITY_Context Caption Pattern (cross-video)|Context Caption Pattern (cross-video)]]
- [[_COMMUNITY_Co-Branded CTA Pattern (cross-video)|Co-Branded CTA Pattern (cross-video)]]
- [[_COMMUNITY_Franchise Anticipation Pattern (cross-video)|Franchise Anticipation Pattern (cross-video)]]
- [[_COMMUNITY_B-Roll Cutaway Pattern (cross-video)|B-Roll Cutaway Pattern (cross-video)]]
- [[_COMMUNITY_Niche Tag (cross-video)|Niche Tag (cross-video)]]
- [[_COMMUNITY_Platform Tag (cross-video)|Platform Tag (cross-video)]]

## God Nodes (most connected - your core abstractions)
1. `Billie Eilish Goes Sneaker Shopping With Complex` - 18 edges
2. `Tyla Goes Sneaker Shopping With Complex` - 16 edges
3. `Sneaker Shopping Franchise (Complex Originals)` - 5 edges
4. `Callback / Running Bit` - 3 edges
5. `Delayed-Payoff Franchise Reveal` - 3 edges
6. `On-Screen Context Caption` - 3 edges
7. `Co-Branded Promotional CTA` - 3 edges
8. `Franchise Shell Anticipation` - 3 edges
9. `Billie Eilish (guest)` - 3 edges
10. `Takashi Murakami` - 3 edges

## Surprising Connections (you probably didn't know these)
- `Sneaker Shopping Franchise (Tyla Episode)` --semantically_similar_to--> `Sneaker Shopping Franchise (Complex Originals)`  [INFERRED] [semantically similar]
  raw/tyla-sneaker-shopping-complex.md → raw/billie-eilish-sneaker-shopping-complex.md
- `YouTube` --semantically_similar_to--> `YouTube`  [INFERRED] [semantically similar]
  raw/tyla-sneaker-shopping-complex.md → raw/billie-eilish-sneaker-shopping-complex.md
- `Celebrity Interview Branded Content (niche)` --semantically_similar_to--> `Celebrity Interview Branded Content (niche)`  [INFERRED] [semantically similar]
  raw/tyla-sneaker-shopping-complex.md → raw/billie-eilish-sneaker-shopping-complex.md
- `Delayed-Payoff Franchise Reveal (Branded Receipt Card)` --semantically_similar_to--> `Delayed-Payoff Franchise Reveal`  [INFERRED] [semantically similar]
  raw/tyla-sneaker-shopping-complex.md → raw/billie-eilish-sneaker-shopping-complex.md
- `B-Roll Cutaway During Exposition` --semantically_similar_to--> `B-Roll Cutaway During Exposition`  [INFERRED] [semantically similar]
  raw/tyla-sneaker-shopping-complex.md → raw/billie-eilish-sneaker-shopping-complex.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Confirmed Recurring Retention Devices (vs. Eilish Episode)** — raw_tyla_sneaker_shopping_complex_delayed_payoff_reveal, raw_tyla_sneaker_shopping_complex_context_caption_overlay, raw_tyla_sneaker_shopping_complex_b_roll_cutaway_during_exposition, raw_tyla_sneaker_shopping_complex_co_branded_promotional_cta, raw_tyla_sneaker_shopping_complex_franchise_shell_anticipation [INFERRED 1.00]
- **New Structural Monetization Beats** — raw_tyla_sneaker_shopping_complex_sponsor_bumper_cold_open, raw_tyla_sneaker_shopping_complex_mid_roll_sponsor_ad_read, raw_tyla_sneaker_shopping_complex_jd_sports [INFERRED 1.00]
- **Checkout-Segment Climax Mechanics** — raw_tyla_sneaker_shopping_complex_surprise_bonus_gift, raw_tyla_sneaker_shopping_complex_delayed_payoff_reveal, raw_tyla_sneaker_shopping_complex_franchise_shell_anticipation [INFERRED 0.85]

## Communities (9 total, 3 thin omitted)

### Community 0 - "Tyla Episode Core & Sponsors"
Cohesion: 0.31
Nodes (9): A*Pop (Tyla album), Complex (publisher), Flight Club (NYC venue), JD Sports (sponsor), Mid-Roll Sponsor Ad Read, Sponsor Bumper Cold Open, Stylized Chapter-Title Text Card, Tyla (guest, artist) (+1 more)

### Community 1 - "Eilish Episode Core & Unique Hooks"
Cohesion: 0.43
Nodes (7): Audio Sting Section Marker, Billie Eilish (guest), Callback / Running Bit, Host Joe (Complex), In Medias Res Guest Reveal, Stadium Goods, NYC, Billie Eilish Goes Sneaker Shopping With Complex

### Community 2 - "Delayed-Payoff Pattern (cross-video)"
Cohesion: 0.40
Nodes (5): Cold Open Curiosity Hook, Delayed-Payoff Franchise Reveal, Sneaker Shopping Franchise (Complex Originals), Delayed-Payoff Franchise Reveal (Branded Receipt Card), Sneaker Shopping Franchise (Tyla Episode)

### Community 3 - "Context Caption Pattern (cross-video)"
Cohesion: 0.50
Nodes (4): On-Screen Context Caption, Garage Magazine, Takashi Murakami, On-Screen Context Caption (Album Fact Lower-Third)

### Community 4 - "Co-Branded CTA Pattern (cross-video)"
Cohesion: 0.67
Nodes (3): Co-Branded Promotional CTA, When We All Fall Asleep, Where Do We Go?, Co-Branded Promotional CTA

### Community 5 - "Franchise Anticipation Pattern (cross-video)"
Cohesion: 0.67
Nodes (3): Franchise Shell Anticipation, Franchise Shell Anticipation, Surprise Bonus Gift Reveal

## Knowledge Gaps
- **5 isolated node(s):** `Audio Sting Section Marker`, `Stadium Goods, NYC`, `Complex (publisher)`, `Flight Club (NYC venue)`, `A*Pop (Tyla album)`
  These have ≤1 connection - possible missing edges or undocumented components.
- **3 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Tyla Goes Sneaker Shopping With Complex` connect `Tyla Episode Core & Sponsors` to `Delayed-Payoff Pattern (cross-video)`, `Context Caption Pattern (cross-video)`, `Co-Branded CTA Pattern (cross-video)`, `Franchise Anticipation Pattern (cross-video)`, `B-Roll Cutaway Pattern (cross-video)`, `Niche Tag (cross-video)`, `Platform Tag (cross-video)`?**
  _High betweenness centrality (0.502) - this node is a cross-community bridge._
- **Why does `Billie Eilish Goes Sneaker Shopping With Complex` connect `Eilish Episode Core & Unique Hooks` to `Delayed-Payoff Pattern (cross-video)`, `Context Caption Pattern (cross-video)`, `Co-Branded CTA Pattern (cross-video)`, `Franchise Anticipation Pattern (cross-video)`, `B-Roll Cutaway Pattern (cross-video)`, `Niche Tag (cross-video)`, `Platform Tag (cross-video)`?**
  _High betweenness centrality (0.496) - this node is a cross-community bridge._
- **Why does `Sneaker Shopping Franchise (Complex Originals)` connect `Delayed-Payoff Pattern (cross-video)` to `Eilish Episode Core & Unique Hooks`, `Franchise Anticipation Pattern (cross-video)`?**
  _High betweenness centrality (0.059) - this node is a cross-community bridge._
- **What connects `Audio Sting Section Marker`, `Stadium Goods, NYC`, `Complex (publisher)` to the rest of the system?**
  _6 weakly-connected nodes found - possible documentation gaps or missing edges._