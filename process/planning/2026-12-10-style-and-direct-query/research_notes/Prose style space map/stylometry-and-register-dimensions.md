# Stylometry and Register Dimensions — Measurable Axes of English Prose Style

Scope: English written prose (not speech, not poetry). Goal is a dense set of named,
measurable axes with how each is measured and the scholarship that established it, usable
as coordinates for positioning a "style pack".

## Stylometric features: what each captures about voice, and how stable

### Takeaway
A compact feature set recurs across a century of authorship work: sentence-length mean and
its spread ("burstiness"), function-word / most-frequent-word frequencies (the single most
discriminating family), lexical density (content-word proportion), vocabulary-richness
indices that try to defeat text-length bias (Guiraud, Herdan, Yule's K, MTLD/vocd-D), mean
word length, and punctuation/clause counts. Function words are the workhorse because they are
high-frequency, grammaticalized, and largely topic-independent, so they stay stable within an
author across topics while separating authors.

### Cited Findings

Sentence length and burstiness
- The statistical study of sentence length as a style marker goes back to Yule (1939) and Williams (1940) in *Biometrika*, used including for disputed authorship — [Lancaster stylistics / Stylometry survey](https://Wikipedia.com/wiki/Stylometry)
- Averages hide structure: an author alternating long and short sentences can share a mean with an author of uniform mid-length sentences, which is the standard argument for reporting the standard deviation of sentence length alongside the mean — [Wikipedia: Stylometry](https://Wikipedia.com/wiki/Stylometry)
- "Burstiness" is not standardized. Some papers define it as the standard deviation (or variance) of sentence lengths or of sentence-level perplexities; human writing shows high burstiness (varying complexity) while autoregressive model output tends to be more uniform — [arXiv 2507.10475](https://arxiv.org/pdf/2507.10475). Other papers define burstiness as the coefficient of variation σ/μ of a word-frequency vector — [arXiv 1503.00339](https://arxiv.org/pdf/1503.00339)
- Empirically useful: a PAN 2026 style-change system found that adding sentence-length variance plus punctuation rate raised hard-tier macro-F1 from 0.555 to 0.582 — [CEUR Vol-4283 paper414](https://ceur-ws.org/Vol-4283/paper414.pdf)

Function words / most-frequent words (Mosteller & Wallace; the Federalist)
- Mosteller & Wallace (1963, *JASA*) used rates of function words — articles, prepositions, conjunctions — chosen because they are stylistically neutral and less topic-dependent; starting premise was that Hamilton and Madison use the same words at different rates, so the rates discriminate. They combined a classical discriminant analysis with a Bayesian analysis and concluded Madison wrote all 12 disputed papers — [Mosteller & Wallace 1963 (gwern mirror)](https://Www.Gwern.net/doc/statistics/bayes/1963-mosteller.pdf); [intro to inference, Nerbonne](https://www.let.rug.nl/nerbonne/papers/intro-inference-disputed-authorship-07.pdf)
- Often called the first Bayesian case study; book version is *Applied Bayesian and Classical Inference: The Case of the Federalist Papers* (Springer, 1984) — [search synthesis](https://www.sfu.ca/~tswartz/papers/JSPI4655.pdf)
- Why function words discriminate: high frequency, highly grammaticalized roles, and low dependence on subject matter make them resilient to topic variation; where no objective function-word list exists, researchers substitute the corpus's most common words, which tend to be structural rather than content words — [Argamon & Levitan, "Measuring the Usefulness of Function Words for Authorship Attribution" (ACH/ALLC 2005)](https://hcmc.uvic.ca/eol/ach.allc.2005/text.xq%3Fid=162)
- Argamon & Levitan found that using the most frequent words in the corpus as features gave the highest overall discrimination for both author and nationality attribution, and that function words remain "surprisingly useful" decades on — [Argamon & Levitan 2005](https://hcmc.uvic.ca/eol/ach.allc.2005/text.xq%3Fid=162); [abstract](https://dh-abstracts.library.virginia.edu/works/451)

Burrows's Delta (what it measures, how many words)
- Delta (Burrows 2002) measures the difference between texts via differences in the relative frequencies of the most frequent words (nMFW) across a corpus; counts are converted to relative frequencies so texts of different length compare — [Mathematical Explanation of Burrows's Delta](https://dh-abstracts.library.virginia.edu/works/639); [search synthesis](https://dh-abstracts.library.virginia.edu/works/2693)
- Mechanics: each of the n most frequent words is z-scored across the corpus (relative frequency minus corpus mean, divided by corpus standard deviation); Delta between two texts is the mean absolute difference of those z-scores — i.e. an L1 / Manhattan distance over standardized frequency profiles — [Argamon 2008, "Interpreting Burrows's Delta", *LLC* 23(2):131–147, via synthesis](https://researchr.org/publication/Argamon08/bibtex)
- Word-list size: Burrows's original used 150 words; accuracy drops when cut from 150 to 40; later work found much larger lists (often 800–1000 MFW) can do better — [search synthesis of Delta literature](https://dh-abstracts.library.virginia.edu/works/389)
- Argamon's probabilistic reading: ranking by Manhattan distance corresponds to a Laplace distribution, so z-scoring estimates Laplace parameters by sample mean/SD (the MLE would use the median instead); his Gaussian-derived "Quadratic Delta" uses squared Euclidean distance on z-scores. In practice L1 Burrows Delta consistently beats Quadratic Delta despite the latter's cleaner theory — [Argamon 2008 synthesis](https://researchr.org/publication/Argamon08/bibtex); [HSE Delta lecture notes](https://spb.hse.ru/data/2023/11/07/2054820426/%E2%84%9611.%20Burrows's%20Delta.pdf)
- Delta is widely treated as a "gold standard" baseline against which newer methods are compared — [search synthesis](https://dh-abstracts.library.virginia.edu/works/2693)

Lexical density (content-word proportion)
- Lexical density = proportion of content words (lexical items: nouns, lexical verbs, adjectives, most adverbs) in a discourse, measured against total words or against clauses (Halliday's clause-based version) — [Wikipedia: Lexical density](https://www.Wikipedia.com/wiki/Lexical_density)

Vocabulary richness / type-token ratio and length-robust variants
- Plain TTR = types / tokens (distinct words over running words); its central flaw is text-length dependence — longer samples give systematically lower TTR, so raw TTR is not comparable across texts of different length — [Lund LWPL article](https://journals.lub.lu.se/LWPL/article/download/2273/1848); [LexicalRichness docs](https://lexicalrichness.readthedocs.io/en/latest/details.html)
- Root TTR (Guiraud 1954/1960) = t / √w (types over square root of tokens), the "index of Guiraud" — damps the length effect; Daller et al. (2003) prefer it over the D measure — [LexicalRichness details](https://lexicalrichness.readthedocs.io/en/latest/details.html); [Lund LWPL](https://journals.lub.lu.se/LWPL/article/download/2273/1848)
- Corrected TTR (Carroll 1964) = t / √(2w) — [LexicalRichness details](https://lexicalrichness.readthedocs.io/en/latest/details.html)
- Herdan's C / log-TTR (Herdan 1960, 1964) = log(t) / log(w) — logarithmic transform to reduce length sensitivity — [LexicalRichness details](https://lexicalrichness.readthedocs.io/en/latest/details.html)
- Maas index (Maas 1972), Yule's K and Yule's I (Yule 1944; validated by Tweedie & Baayen 1998), Simpson's D (Simpson 1949) are the frequency-spectrum-based richness measures; Yule's K is built from the frequency spectrum (how many word types occur exactly i times) and was found by Tweedie & Baayen (1998) to be among the most text-length-stable constants — [LexicalRichness details](https://lexicalrichness.readthedocs.io/en/latest/details.html); [lex-debug details](https://lex-debug.readthedocs.io/en/stable/details.html)
- Newer length-robust diversity measures: MTLD (measure of textual lexical diversity) and HD-D/vocd-D are the modern standards cited by McCarthy & Jarvis (2007) alongside the classic indices — [LexicalRichness README](https://lexicalrichness.readthedocs.io/en/latest/README.html)

### Inferences
- A non-redundant stylometric coordinate set for a style pack would be roughly: (1) mean sentence length, (2) sentence-length SD / coefficient of variation (burstiness), (3) a function-word / top-n-MFW frequency profile (the Delta vector itself), (4) lexical density, (5) one length-robust richness index (Yule's K or MTLD, not raw TTR), (6) mean word length, (7) punctuation rates, (8) subordination/clause counts. These map cleanly onto the "measured how" requirement.
- Delta is less a feature than a *distance* over the MFW feature vector; for a style-pack coordinate system the underlying object is the z-scored MFW frequency profile, and Delta/Quadratic-Delta are alternative metrics on it.

### Gaps
- The exact algebraic notation for Yule's K, Yule's I, Herdan's C, Maas, MTLD, HD-D could not be transcribed from the two documentation pages because every formula is embedded as an SVG image, not text. The standard literature form of Yule's K is K = 10^4 · (Σ_i i²·V_i − N) / N² where V_i is the count of word types occurring exactly i times and N is total tokens (Yule 1944; Tweedie & Baayen 1998), but this specific algebraic form was not confirmed from a fetched primary page in this session and should be checked against Tweedie & Baayen (1998) before use.
- Did not read the full Argamon (2008) paper (behind doi 10.1093/llc/fqn003); the geometric/probabilistic claims come from secondary summaries.

## Biber's multidimensional (MD) register analysis (1988)

### Takeaway
Biber (1988) factor-analyzed 67 linguistic features over ~481 texts in 23 spoken/written
registers; co-occurrence patterns yielded a small number of dimensions, interpreted
functionally. Dimension 1 (Involved vs Informational) and Dimension 2 (Narrative vs
Non-narrative) are the two that most separate prose genres: academic/essay/press sit at the
informational-nonnarrative pole, fiction at the narrative pole, with Dimension 5
(Abstract/impersonal) and Dimension 3 (Explicit vs situation-dependent reference) pulling
academic prose further toward abstract, elaborated, explicit reference.

### Cited Findings

Origin and the dimension-count discrepancy
- Biber 1988 (*Variation across Speech and Writing*, Cambridge) is the first full MD analysis; factor analysis of 67 features, 23 registers — [De Gruyter chapter](https://www.degruyterbrill.com/document/doi/10.1075/scl.60.005bib/pdf); [Lancaster corpus-stats MD primer](https://corpus-stats.lancaster.ac.uk/docs/multidimensional.pdf)
- Sources disagree on count: most say **six** interpreted dimensions; the University of Bamberg teaching pages present **seven** (Biber extracted seven factors; the seventh is weakly loaded and often not counted as an interpreted dimension). Treat "six dimensions" as canonical and Dimension 7 ("academic hedge") as the disputed extra — [Bamberg 2.3 Dimensions of English](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html); [Heidelberg MDA chapter](https://heiup.uni-heidelberg.de/catalog/view/1157/1991/115455)

The dimensions, with feature loadings and register poles (loadings from the Bamberg transcription of Biber 1988 Table 1; some entries flagged by that page as garbled)
- **Dimension 1 — Involved vs Informational Production.** Positive (involved): private verbs (.96), THAT-deletion (.91), contractions (.90), present-tense verbs (.86), 2nd-person pronouns (.86), DO as pro-verb (.82), analytic negation (.78), demonstrative pronouns (.76), general emphatics (.74), 1st-person pronouns (.74), pronoun IT (.71), BE as main verb (.71). Negative (informational): nouns (−.80), word length (−.58), prepositions (−.54), type/token ratio (−.54), attributive adjectives (−.47). High: telephone/face-to-face conversation, personal letters. Low (informational): academic prose and press reportage (~−15), official documents, press reviews, biographies — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- **Dimension 2 — Narrative vs Non-narrative Concerns.** Positive (narrative): past-tense verbs (.90), 3rd-person pronouns (.73), perfect aspect (.48), public verbs (.43), synthetic negation (.40), present participial clauses (.39). Negative: present-tense verbs (−.47), attributive adjectives (−.41), past-participle WHIZ deletions (−.34), word length (−.31). High: all fiction (romance, mystery, science, general, adventure). Low: broadcasts (~−3), official documents, academic prose, professional letters — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html); [Bamberg 2.4 corroboration](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/24Furthermultidimensionalstudies.html)
- **Dimension 3 — Explicit (elaborated) vs Situation-dependent Reference.** Positive (explicit): WH relative clauses on object positions (.63), pied-piping (.61), WH relatives on subject positions (.45), phrasal coordination (.36), nominalizations (.36). Negative (situation-dependent): time adverbials (−.60), place adverbials (−.49), adverbs (−.46). High (explicit): official documents (highest), professional letters, press reviews, academic prose. Low: broadcasts (~−9), telephone and face-to-face conversation, romance fiction — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- **Dimension 4 — Overt Expression of Persuasion/Argumentation.** Positive: infinitives (.76), prediction modals (.54), suasive verbs (.49), conditional subordination (.47), necessity modals (.46), split auxiliaries (.44). No strong negatives. High (argumentative): professional letters, editorials. Low: broadcasts, press reviews, adventure fiction — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- **Dimension 5 — Abstract vs Non-abstract (impersonal) Style.** Positive (abstract): conjuncts (.48), agentless passives (.43), past participial clauses (.42), BY-passives (.41), past-participle WHIZ deletions (.40), other adverbial subordinators (.39). High (abstract): academic prose, official documents. Low: telephone/face-to-face conversation, romance fiction — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- **Dimension 6 — (On-line) Informational Elaboration.** Positive: THAT-clauses as verb complements (.56), demonstratives (.55), THAT-relatives on object positions (.46), THAT-clauses as adjective complements (.36). Interpreted as informational elaboration produced under time constraints; high in informational spoken registers and prepared/spontaneous speeches — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- **Dimension 7 (disputed) — "Academic hedge".** Positive: SEEM/APPEAR (.35), downtoners (.33), adverbs (.31), concessive subordination (.30), attributive adjectives (.30); common in academic texts. Weakly loaded; not consistently counted — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)

Which dimensions separate prose genres
- D1 and D2 do most of the fiction/essay/academic separation: fiction scores high on D2 (narrative) and toward the involved end of D1 relative to academic prose; academic prose and press reportage sit at the strongly informational (negative) D1 pole (~−15) and low on D2 — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- Romance, mystery and science fiction are positioned high on Dimension 2 (narrative); academic prose and official documents low — [Bamberg 2.4](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/24Furthermultidimensionalstudies.html)
- Academic prose is further distinguished by high Dimension 3 (explicit/elaborated reference) and high Dimension 5 (abstract/impersonal), i.e. nominalized, passivized, explicitly subordinated, agent-suppressing prose — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- Biber & Finegan (1989), a diachronic follow-on, tracked fiction's D1 score rising from −1.0 (17th c.) to 11.6 (19th c.) and D5 from 0.8 to −1.6, showing these dimensions also capture historical style drift (different study, not the 1988 register scores) — [search synthesis](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_23/52OverviewofBiberanfFinegansstud.html)

### Inferences
- Several Biber D1 features are the same quantities stylometry measures directly: type/token ratio, word length, noun and preposition rates, pronoun rates. So the Biber dimensions and the classic stylometric features are not independent frameworks — D1 is essentially a functional interpretation of a lexical-density / nominal-style axis that stylometry measures atomically.
- For a style pack, Biber's D1 (involved↔informational), D2 (narrative↔expository), D3 (explicit/elaborated↔situation-dependent), D4 (persuasive), and D5 (abstract/impersonal↔concrete/personal) form a ready-made five-axis coordinate frame already validated to separate prose genres, each decomposable into countable features.

### Gaps
- Exact Biber 1988 numeric factor scores for specific registers (fiction, essay, academic) on each dimension were not recovered from fetched pages — only the relative poles and the ~−15 D1 figure for academic/press. These live in tables in the 1988 book and the jan.ucc.nau.edu Biber (1995) PDF, which was listed but not fetched.
- The Bamberg transcription flags its own Table 1 as "garbled in places"; a few loading values are assigned from surrounding text. Loadings should be cross-checked against Biber 1988 Appendix before being quoted as exact.

## Which features most distinguish authors, and which are redundant

### Takeaway
Function words / high-frequency words are the strongest and most robust author discriminators
(the Mosteller–Wallace lineage, confirmed by Argamon & Levitan 2005 and the durability of
Burrows's Delta over the top 150–1000 words). Many other "features" are correlates of the same
underlying nominal-vs-involved axis — raw TTR, word length, noun/preposition rate and lexical
density co-vary and co-load on Biber's Dimension 1, so using all of them adds little
independent signal.

### Cited Findings
- Most frequent words give the highest overall author discrimination among tested feature families; function words are valued for individual distinctiveness and resilience to topic — [Argamon & Levitan 2005](https://hcmc.uvic.ca/eol/ach.allc.2005/text.xq%3Fid=162)
- Delta's accuracy is carried by the top ~150 MFW and improves with larger MFW lists up to ~800–1000, which is direct evidence that the discriminating signal lives in the frequent-word stratum, not in rare content words — [Delta literature synthesis](https://dh-abstracts.library.virginia.edu/works/389)
- One line of work argues the author signal is specifically the *profile of deviation* across the most frequent words (not any single word), which is why a distance over the whole z-scored MFW vector (Delta) works — [search synthesis](https://www.doi.org/10.1093/LLC/FQX023)
- Redundancy: in Biber's D1, type/token ratio (−.54), word length (−.58), nouns (−.80), prepositions (−.54) and attributive adjectives (−.47) all load together on the informational pole against involved features — they measure one co-occurring bundle, i.e. they are statistically correlated, not independent axes — [Bamberg 2.3](https://www.uni-bamberg.de/fileadmin/eng-ling/fs/Chapter_21/23DimensionsofEnglish.html)
- Counter-position: Grieve (2005) argues the best attribution uses as many textual measurements as possible, i.e. breadth over parsimony — so "redundant" features can still add marginal accuracy even when correlated — [search synthesis](https://hcmc.uvic.ca/eol/ach.allc.2005/text.xq%3Fid=162)
- Method/scale dependence: Argamon & Levitan note the relative power of features changes with dataset scale, so "which feature wins" is not absolute — [Argamon & Levitan 2005](https://hcmc.uvic.ca/eol/ach.allc.2005/text.xq%3Fid=162)
- A broad stylometric feature taxonomy (lexical, character, syntactic, semantic, structural) is catalogued in a 2019 survey, useful for the full feature inventory — [Survey on Stylometric Text Features (HSE)](https://www.hse.ru/data/2021/11/25/1448867181/6.2019-A%20Survey%20on%20Stylometric%20Text%20Features.pdf)

### Inferences
- The factor-analytic result (Biber) and the attribution result (Delta/Argamon) converge: both say the real dimensionality of style is far below the number of raw features, because features cluster. A principled style-pack coordinate system should therefore reduce correlated features (TTR, word length, noun rate, lexical density) to one "nominal/informational density" axis rather than treat them as separate coordinates.
- Function-word frequency and the Biber D1 feature bundle are two measurements of overlapping phenomena; the function-word vector is the finer-grained, more author-specific version, while D1 is the coarser genre-level version.

### Gaps
- No single fetched source ranks every classic feature by discriminative power head-to-head on one corpus; the "function words win" claim rests on Argamon & Levitan's specific tasks plus the Delta literature, not a universal benchmark.
- Did not quantify how correlated specific pairs (e.g. lexical density vs mean word length) are with a reported r value from a primary study; the redundancy claim is inferred from shared factor loadings, not from a published correlation matrix.
