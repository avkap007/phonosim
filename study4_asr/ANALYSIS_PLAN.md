# Study 4 analysis plan: the Hindi layer applied to word recognition with a small phone recogniser

Frozen before any real L2-ARCTIC clip is run through the recogniser. Written Nov 30, 2026.

## Question
Does the explicit Hindi layer help a small, local speech recogniser identify Hindi speakers' words containing v or w, and does it help Hindi speakers more than speakers of the other five L1s?

## What was known before freezing
- Studies 1 to 3 (L2-ARCTIC annotations): Hindi speakers swap v and w far more than other groups; the hand-built Hindi layer predicts their substitutions, mainly through v/w.
- The word-count step was run on the TextGrids (about 1,500 v/w word tokens per speaker; 395 v/w word types). No audio was cut or recognised.
- Allosaurus was timed on synthetic noise only. The scoring code was tested on made-up data only. That test showed that the Hindi layer makes v/w swaps free, so true v/w minimal pairs (vest/west) tie under it.

## Data
- L2-ARCTIC v5.0 scripted speech, all 24 speakers (4 per L1), all sentences with TextGrid alignments. Annotations are not used.
- **v/w set:** every word whose aligned pronunciation contains V or W. Per speaker, at most 3 tokens of each word type, chosen at random (seed 2026).
- **Control set:** words with no V or W, the same number per speaker as the v/w set and matched on number of phones (bins 1 to 5, 6+), at most 3 tokens per type, chosen at random (seed 2026).
- Each token is cut from the word boundaries with 50 ms on each side, converted to mono 16 kHz. Words shorter than 80 ms are dropped.
- Code: `code/select_and_cut.py`.

## Recogniser
Allosaurus (pip package, pretrained "latest" model, uni2005), restricted to its English phone inventory (`lang_id="eng"`), top-1 output. Runs locally on CPU; no language model. Code: `code/recognise.py`.

## Matching
- **Closed vocabulary:** every word type in the v/w and control sets (real words only, no made-up competitors). Each type's pronunciation is its most common aligned ARPAbet form, converted to IPA.
- Each recognised phone string is matched to every vocabulary entry by weighted edit distance. Insertions and deletions cost 1. The top entry is the system's answer.
- **Three substitution-cost schemes:**
  1. **Uniform:** 0 for the same phone, 1 otherwise.
  2. **PanPhon:** min(1, differing PanPhon features / 6).
  3. **Hindi layer:** as PanPhon, but each English consonant is first replaced by its Hindi category from the frozen v2 table (`icphs2027/data/hindi_inventory_v2.yaml`). v and w both become ʋ, so a v/w swap costs 0.
- **Ties:** if several entries share the lowest cost, the token scores 1/k when the target is among the k tied entries (expected accuracy under random tie-breaking; "frac"). A strict score (1 only if the target is the unique best) is also kept.
- Code: `code/score.py`.

## Tests
- **H1 (help for Hindi speakers):** on Hindi speakers' v/w words, the Hindi-layer scheme is more accurate than the PanPhon scheme. Exact one-sided McNemar test on strict outcomes; the frac accuracy gain and per-speaker gains are reported.
- **H2 (specific to Hindi speakers):** each speaker's gain (Hindi-layer minus PanPhon frac accuracy on v/w words); the mean gain of the 4 Hindi speakers minus the mean of the other 20. One-sided exact permutation test over all 10,626 ways to label 4 of the 24 speakers as Hindi.
- **H3 (no harm):** on Hindi speakers' control words, Hindi-layer minus PanPhon frac accuracy, with a 95% bootstrap interval (speakers, then tokens, resampled; 2,000 draws). Expected near 0.
- alpha = .05 for H1 and H2. All results are reported whatever their direction.

## Secondary and descriptive
- Uniform against PanPhon, per group.
- Accuracy table per L1 group, set and scheme.
- **Recogniser audit:** among v/w words containing only one of V or W, the share whose recognised string contains the partner sound and not the target, per L1 group. This shows whether the recogniser itself hears Hindi speakers' v/w as swapped.

## How results will be read
- **Positive:** H1 and H2 hold. The layer helps Hindi speakers' v/w words specifically, without hurting control words.
- **Null:** possible reasons include the recogniser already outputting the canonical sound, reduced function words ("of", "was") losing the v or w, or v/w minimal-pair ties cancelling gains. The audit and the per-word results will show which.
- **Known trade-off:** the layer cannot separate true v/w minimal pairs. A null result driven by ties will be reported as a property of a merged-category layer, not tuned away.

## Deviations
Any change after freezing is logged here with its reason.
