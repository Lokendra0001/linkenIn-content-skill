# Typography Library: Infographics and Carousels

Typography is a main part of each infographic's identity, chosen per post like the layout and the palette. It is
never a fixed house style, and never "a bold black sans headline" by default. Step 08 writes a typography plan
from this file into every image prompt; Step 09 checks the real image against it.

`references/visual-quality-standards.md` (section 8) owns the rest of the design bar. This file owns type.

## 1. What decides the typography

Choose from the story, not from habit:

| Signal | Pulls towards |
|---|---|
| Topic and information type (news, research, how-to, comparison, launch, concept) | The font category (section 2) |
| Layout archetype (standards section 8) | Whiteboard look → handwritten (Caveat + Patrick Hand); chart-led and research → serif or editorial; system diagram → technical or modern sans |
| Storytelling approach (analysis, warning, walkthrough, opinion) | Editorial italic for insight, modern sans for explanation, handwritten for teaching |
| Audience (developers, founders, executives, general professionals) | Technical labels for developers, editorial or serif for executives |
| Emotional tone (calm, urgent, optimistic, serious) | Weight and contrast: lighter and airier for calm, firmer for urgent |
| Content density | Dense pages need a very readable body sans and lighter headings |
| Brand in the story | A face that sits well beside that brand's logo |

Every choice has a reason tied to this post. Never change fonts at random just to be different.

## 2. Font library

Names are a reference, not a closed list; another face is fine when it suits the direction.

| Category | Fonts | Suits |
|---|---|---|
| **A. Editorial italic** | Playfair Display Italic, Cormorant Garamond Italic, Lora Italic, Libre Baskerville Italic, Bodoni Moda Italic, Fraunces Italic, Instrument Serif Italic, Source Serif 4 Italic | Premium editorial, technology news, insight, thought leadership. Headlines, section headings, key statements, highlighted phrases. |
| **B. Modern sans** | Plus Jakarta Sans, Manrope, Inter, DM Sans, Outfit, Sora, Geist, Urbanist, Poppins, General Sans | Technology content, product announcements, technical explanations, business news. Vary the weight; not always Bold or ExtraBold. |
| **C. Elegant serif** | Playfair Display, Cormorant Garamond, Instrument Serif, Libre Baskerville, DM Serif Display, Fraunces, Bodoni Moda, Lora | Research, magazine-style and premium editorial pages. |
| **D. Handwritten** | Caveat, Kalam, Patrick Hand, Architects Daughter, Handlee, Permanent Marker, Gloria Hallelujah | Creative explanations, annotations, educational and hand-drawn infographics. |
| **E. Cursive and script** | Dancing Script, Pacifico, Allura, Great Vibes, Sacramento, Parisienne, Yellowtail | One expressive word or short phrase, a quote. Never descriptions, statistics or technical information. |
| **F. Minimal and light** | Outfit Light, Manrope Light, Urbanist Light, Raleway Light, Jost Light, Montserrat Light, DM Sans Regular | Clean, premium, futuristic, minimalist pages. |
| **G. Technical and mono** | JetBrains Mono, IBM Plex Mono, Space Mono, Fira Code, Geist Mono, Source Code Pro, Space Grotesk (geometric sans, not mono) | Programming, architecture diagrams, cybersecurity, developer tools, technical annotations. |

## 3. Pairings (inspiration, not presets)

| Heading | Body | Direction |
|---|---|---|
| Playfair Display Italic | Inter | Premium editorial |
| Instrument Serif Italic | DM Sans | Modern editorial |
| Cormorant Garamond Italic | Manrope | Sophisticated |
| Lora Italic | Plus Jakarta Sans | Professional storytelling |
| Fraunces Italic | DM Sans | Creative editorial |
| Plus Jakarta Sans | Inter | Modern technology |
| Sora | Manrope | Futuristic technology |
| Caveat | DM Sans | Hand-drawn educational |
| Kalam | Manrope | Creative storytelling |
| Dancing Script | DM Sans | Expressive and friendly |
| Outfit Light | Inter | Minimalist |
| Space Grotesk | IBM Plex Sans | Technical |
| Bodoni Moda Italic | Manrope | Luxury editorial |
| DM Serif Display | Plus Jakarta Sans | Magazine-style |
| JetBrains Mono | Inter | Developer-focused |

## 4. Mixed typography inside one infographic

Contrast comes from style, weight, size, colour and spacing together, not from making everything bold. Give each
role its own treatment:

| Role | Typical treatment |
|---|---|
| Main headline | The heading face: editorial italic, elegant serif, a light or medium sans, handwritten, or geometric sans |
| Key headline phrase | The same face in italic, in the accent colour, or with a hand-drawn underline; or one word in a script or handwritten face |
| Section headings | A medium weight of the heading face (or its italic), clearly smaller than the headline |
| Body lines and labels | A clean sans at regular weight |
| Statistics | A bold modern sans, large, tight |
| Technical labels (CVE ids, versions, commands) | Monospace, when the page has them |
| Annotations | Handwritten, sparingly, with a small arrow |
| Source line | The body sans, small, regular |

Two complementary families is the norm. A third is allowed only for annotations or technical labels, when it
clearly helps.

Headline treatments to draw on: an editorial italic headline; an elegant serif; regular and italic mixed in one
headline; a light, large minimalist headline; a handwritten headline; one word in another style; an
accent-coloured phrase; a handwritten underline; magazine-style stacking; modern geometric type. A headline does
not need to be oversized, black or extra bold to win attention: composition and contrast do it.

## 5. What to avoid

- Extremely bold black headlines as the default, and the same heading font on unrelated topics.
- Condensed or compressed poster faces.
- Very thick section headings, or one weight used for everything.
- Script or cursive for long lines, statistics or technical content.
- Typography that ignores the chosen layout and direction.
- Repeating the typography of the previous two infographics when the topics are unrelated. Look up their
  `Typography:` block in the earlier runs' `step-08/data/posts/<post>/prompts/*.txt` before choosing.

Within one infographic, and across all pages of one carousel, the typography stays consistent.

## 6. The typography plan (written into every image prompt)

Decide it before writing the prompt, then include it as a `Typography:` block. It names:

- the overall direction in a few words ("premium technology editorial");
- the headline font, weight and style, and the treatment of the key phrase;
- the section heading font and weight;
- the body font and weight;
- the statistics treatment;
- technical labels or annotations, if any;
- text colours (ink, muted, accent);
- relative sizes (headline against section headings against body) and comfortable line spacing;
- a readability note for the phone (minimum body size relative to the page, strong contrast).

**Name the font and describe how it looks.** Image models approximate typefaces, so the description does the
work: "Playfair Display Italic: a high-contrast serif italic with thin hairlines, sharp serifs and a graceful
slant". Never "use professional fonts" or "modern typography".

Example block (a security news story; an example of the method, not a security template):

> Typography: premium technology editorial. Headline in Playfair Display Italic, regular weight: a high-contrast
> serif italic with thin hairlines and a graceful slant, dark ink, with the phrase "step one" in the accent
> colour. Section headings in the same italic, medium size. Body lines and labels in Inter Regular: a neutral,
> open sans, dark grey. Statistics in Inter Bold, large. The CVE id in JetBrains Mono, small. Source line in Inter
> Regular, small, grey. The headline is about three times the section heading size and the body is easy to read on
> a phone; generous line spacing.

Where type is set in code (videos, Step 08 section 4a), use real font files that are bundled or openly licensed
(for example the SIL Open Font License) and placed in `assets/fonts/`; check the licence before adding one.

## 7. Typography review (Step 08 candidates and Step 09)

On the actual image:

- Does the type match the plan's direction, and do the faces complement each other?
- Is the headline attractive and readable; are weights balanced rather than uniformly heavy?
- Is every word readable on a phone, with comfortable letter spacing and line height?
- Are italic, script and handwritten faces used where they suit, never for dense or technical text? (The whiteboard look sets all its short lines in handwriting; that is intended.)
- Is any text overlapping, clipped, distorted or misspelled?
- Does decorative type get in the way of the information?
- Does it repeat the previous two infographics' typography without a reason?

Unsuitable typography is `off_style`: revise the plan and generate again.

## 8. How different stories come out

| Story | Direction | Headline | Section headings | Body and stats | Extra |
|---|---|---|---|---|---|
| Security incident report | Premium technology editorial | Playfair Display Italic, key phrase in the accent | Playfair Display Italic, medium | Inter Regular; stats Inter Bold | CVE ids in JetBrains Mono |
| Product launch | Futuristic technology | Sora SemiBold, one word in the accent | Sora Medium | Manrope Regular; stats Sora Bold | none |
| Research report with a chart | Magazine-style | DM Serif Display | Plus Jakarta Sans SemiBold | Plus Jakarta Sans Regular; stats DM Serif Display | none |
| How a concept works (whiteboard) | Hand-drawn educational | Caveat Bold with a marker underline | Caveat | DM Sans Regular | Handwritten arrows and notes |
| Developer tool or architecture | Technical | Space Grotesk Medium | Space Grotesk Medium, small caps feel | IBM Plex Sans Regular | Node labels in IBM Plex Mono |
| Industry trend or opinion | Modern editorial | Instrument Serif, regular and italic mixed | DM Sans Medium | DM Sans Regular; stats DM Sans Bold | one handwritten annotation |
| Calm explainer for founders | Minimalist | Outfit Light, large | Outfit Regular | Inter Regular; stats Outfit Medium | none |
