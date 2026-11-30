# Gold-plan review (S3a milestone 4)

Drafts are provisional. Mark each row `ok` or describe the fix in the last column.
Not frozen: the split hash is recorded only after this review is approved.

## Part A: disputed and consequential cases (please review all)

| id | stratum | query | drafted plan | reasons | verdict |
|---|---|---|---|---|---|
| chatgpt-R0096 | ambiguous | Markdown links footnotes and diagrams | no constraints; ambiguous: markdown; topic: markdown links footnotes diagrams | ambiguous: 'markdown' read as topic | |
| claude-R0101 | ambiguous | markdown tables pipes and links | no constraints; ambiguous: markdown; topic: markdown tables pipes links | ambiguous: 'markdown' read as topic | |
| claude-R0111 | ambiguous | markdown task lists with x and headings | no constraints; ambiguous: markdown; topic: markdown task lists x headings | ambiguous: 'markdown' read as topic | |
| chatgpt-R0251 | clarification_needed | Markdown headings and links from last week | created=2026-11-16,2026-11-22 (strict_preferred); ambiguous: markdown; topic: markdown headings links | ambiguous: 'markdown' read as topic | |
| claude-R0250 | clarification_needed → temporal | deload week rest days plan, recently updated | no constraints; topic: deload week rest days plan | requested clarification_needed, but the query names the date field: reassigned to temporal; vague time 'recently': no window (D-010) | |
| claude-R0251 | clarification_needed | markdown cheatsheet headings emphasis links, the recent one | no constraints; ambiguous: markdown; topic: markdown cheatsheet headings emphasis links | ambiguous: 'markdown' read as topic; vague time 'recent': no window (D-010) | |
| claude-R0254 | clarification_needed → temporal | budget file rent groceries savings, annual expenses divided by 12, updated recently | no constraints; topic: budget rent groceries savings annual expenses divided 12 | requested clarification_needed, but the query names the date field: reassigned to temporal; vague time 'recently': no window (D-010) | |
| claude-R0258 | clarification_needed → temporal | b+ tree leaves range scans index write cost, edited recently | no constraints; topic: b+ tree leaves range scans index write cost | requested clarification_needed, but the query names the date field: reassigned to temporal; vague time 'recently': no window (D-010) | |
| chatgpt-R0056 | descriptive | slides about PDF table extraction and OCR | type=.pptx,.ppt (strict_preferred); type=.pdf (strict_preferred); topic: table extraction ocr | several different file types stated; type 'pdf' differs from the target's real type (pptx) | |
| chatgpt-R0008 | explicit_restrictive | only text files about Markdown code blocks and tables | type=.txt (hard); ambiguous: markdown; topic: markdown code blocks tables | ambiguous: 'markdown' read as topic; hard constraint (excludes files) | |
| claude-R0008 | explicit_restrictive | markdown fenced code blocks and tables, only .txt | type=.txt (hard); ambiguous: markdown; topic: markdown fenced code blocks tables | ambiguous: 'markdown' read as topic; hard constraint (excludes files) | |
| claude-R0011 | explicit_restrictive → out_of_scope | positional encodings queries keys values transformer filetype:pdf | no constraints; topic: positional encodings queries keys values transformer filetype pdf | reassigned explicit_restrictive -> out_of_scope (unsupported operator); unsupported operator: contract keeps it as literal text (no constraint) | |
| chatgpt-R0229 | folder | Markdown tables and links in Docs folder | folder=docs (strict_preferred); ambiguous: markdown; topic: markdown tables links | ambiguous: 'markdown' read as topic | |
| claude-R0229 | folder | markdown tables and links in Docs | folder=docs (strict_preferred); ambiguous: markdown; topic: markdown tables links | ambiguous: 'markdown' read as topic | |
| chatgpt-R0025 | plain_explicit | Markdown links and footnotes Word document | type=.docx,.doc (strict_preferred); ambiguous: markdown; topic: markdown links footnotes | ambiguous: 'markdown' read as topic | |
| chatgpt-R0027 | plain_explicit | Word document explaining Markdown headings and emphasis | type=.docx,.doc (strict_preferred); ambiguous: markdown; topic: explaining markdown headings emphasis | ambiguous: 'markdown' read as topic | |
| chatgpt-R0035 | plain_explicit | Markdown headings and links PowerPoint presentation | type=.pptx,.ppt (strict_preferred); ambiguous: markdown; topic: markdown headings links | ambiguous: 'markdown' read as topic | |
| chatgpt-R0041 | plain_explicit | Markdown task lists and headings PDF | type=.pdf (strict_preferred); ambiguous: markdown; topic: markdown task lists headings | ambiguous: 'markdown' read as topic | |
| claude-R0019 | plain_explicit | word doc about parsing scanned pdfs with OCR and multi-column layouts | type=.docx,.doc (strict_preferred); type=.pdf (strict_preferred); topic: parsing scanned ocr multi-column layouts | several different file types stated; type 'pdfs' differs from the target's real type (docx) | |
| claude-R0025 | plain_explicit | markdown footnotes diagrams link syntax word doc | type=.docx,.doc (strict_preferred); ambiguous: markdown; topic: markdown footnotes diagrams link syntax | ambiguous: 'markdown' read as topic | |
| claude-R0035 | plain_explicit | markdown headings and links pptx | type=.pptx,.ppt (strict_preferred); ambiguous: markdown; topic: markdown headings links | ambiguous: 'markdown' read as topic | |
| claude-R0169 | pure_topical | markdown | no constraints; ambiguous: markdown; topic: markdown | ambiguous: 'markdown' read as topic; single-word query | |
| chatgpt-R0233 | quotes_identity | PDF tables "the velvet compass heuristic" | type=.pdf (strict_preferred); topic: tables | type 'pdf' differs from the target's real type (md) | |
| chatgpt-R0204 | temporal | Markdown task lists file created in March this year | created=2026-03-01,2026-03-31 (strict_preferred); ambiguous: markdown; topic: markdown task lists | ambiguous: 'markdown' read as topic | |
| claude-R0204 | temporal | markdown task lists fenced code blocks written in march | created=2026-03-01,2026-03-31 (strict_preferred); ambiguous: markdown; topic: markdown task lists fenced code blocks | ambiguous: 'markdown' read as topic | |

## Part B: stratified 20 % sample

| id | stratum | query | drafted plan | reasons | verdict |
|---|---|---|---|---|---|
| chatgpt-R0085 | ambiguous | text classification spam labels and class imbalance | no constraints; ambiguous: text; topic: text classification spam labels class imbalance |  | |
| chatgpt-R0086 | ambiguous | PDF parsing font encodings and passage citations | no constraints; ambiguous: pdf; topic: pdf parsing font encodings passage citations |  | |
| chatgpt-R0091 | ambiguous | presentation skills keeping one idea per slide | no constraints; ambiguous: presentation; topic: presentation skills keeping idea per slide |  | |
| chatgpt-R0092 | ambiguous | text classification bag-of-words precision and recall | no constraints; ambiguous: text; topic: text classification bag-of-words precision recall |  | |
| chatgpt-R0095 | ambiguous | word embeddings cosine similarity with GloVe | no constraints; ambiguous: word; topic: word embeddings cosine similarity glove |  | |
| chatgpt-R0105 | ambiguous | text classification precision recall with imbalanced classes | no constraints; ambiguous: text; topic: text classification precision recall imbalanced classes |  | |
| chatgpt-R0108 | ambiguous | PDF parsing scanned images and font encoding problems | no constraints; ambiguous: pdf; topic: pdf parsing scanned images font encoding problems |  | |
| claude-R0079 | ambiguous | word embeddings dense vectors cosine similarity | no constraints; ambiguous: word; topic: word embeddings dense vectors cosine similarity |  | |
| claude-R0084 | ambiguous | PDF parsing multi column reading order | no constraints; ambiguous: pdf; topic: pdf parsing multi column reading order |  | |
| claude-R0088 | ambiguous | presentation skills rehearsing aloud eye contact | no constraints; ambiguous: presentation; topic: presentation skills rehearsing aloud eye contact |  | |
| claude-R0091 | ambiguous | presentation skills one idea per slide and timing the talk | no constraints; ambiguous: presentation; topic: presentation skills idea per slide timing talk |  | |
| claude-R0100 | ambiguous | text classification spam transformers outperform classical | no constraints; ambiguous: text; topic: text classification spam transformers outperform classical |  | |
| claude-R0105 | ambiguous | text classification class imbalance precision recall logistic regression | no constraints; ambiguous: text; topic: text classification class imbalance precision recall logistic regression |  | |
| claude-R0109 | ambiguous | presentation skills answering questions calmly clear message | no constraints; ambiguous: presentation; topic: presentation skills answering questions calmly clear message |  | |
| chatgpt-R0254 | clarification_needed | monthly budget rent groceries and annual expenses from last week | created=2026-11-16,2026-11-22 (strict_preferred); ask created/modified; topic: monthly budget rent groceries annual expenses | clarification expected (created vs modified) | |
| chatgpt-R0256 | clarification_needed | Japan itinerary four Tokyo days from last week | created=2026-11-16,2026-11-22 (strict_preferred); topic: japan itinerary four tokyo days |  | |
| chatgpt-R0257 | clarification_needed | virtual memory page tables from last week | created=2026-11-16,2026-11-22 (strict_preferred); topic: virtual memory page tables |  | |
| chatgpt-R0262 | clarification_needed | team sync slow reviews and release checklist from last week | created=2026-11-16,2026-11-22 (strict_preferred); topic: team sync slow reviews release checklist |  | |
| claude-R0253 | clarification_needed | rrf bm25 dense hybrid search from last week | created=2026-11-16,2026-11-22 (strict_preferred); topic: rrf bm25 dense hybrid |  | |
| claude-R0259 | clarification_needed | rate limiting message queues system design notes from recently | no constraints; ask created/modified; topic: rate limiting message queues system design | clarification expected (created vs modified); vague recency with unstated field: created long ago, edited recently (D-011 proxy); vague time 'recently': no window (D-010) | |
| claude-R0261 | clarification_needed | gps imu sensor fusion noise covariance tuning from last week | created=2026-11-16,2026-11-22 (strict_preferred); topic: gps imu sensor fusion noise covariance tuning |  | |
| chatgpt-R0059 | descriptive | word embeddings deck with king minus man plus woman | type=.pptx,.ppt (strict_preferred); ambiguous: word; topic: word embeddings king minus man plus woman |  | |
| chatgpt-R0061 | descriptive | transformer attention deck about queries keys values and quadratic cost | type=.pptx,.ppt (strict_preferred); topic: transformer attention queries keys values quadratic cost |  | |
| chatgpt-R0066 | descriptive | Raft slides explaining random election timeouts | type=.pptx,.ppt (strict_preferred); topic: raft explaining random election timeouts |  | |
| chatgpt-R0068 | descriptive | tax regime comparison and refund status slides | type=.pptx,.ppt (strict_preferred); topic: tax regime comparison refund status |  | |
| chatgpt-R0070 | descriptive | team sync deck about slow reviews and previous action items | type=.pptx,.ppt (strict_preferred); topic: team sync slow reviews previous action items |  | |
| chatgpt-R0071 | descriptive | slides on three node mesh router and quarterly firmware updates | type=.pptx,.ppt (strict_preferred); topic: three node mesh router quarterly firmware updates |  | |
| claude-R0052 | descriptive | slides on virtual memory paging, LRU and thrashing | type=.pptx,.ppt (strict_preferred); topic: virtual memory paging lru thrashing |  | |
| claude-R0057 | descriptive | java interview prep slides checked exceptions DI | type=.pptx,.ppt (strict_preferred); topic: java interview prep checked exceptions di |  | |
| claude-R0063 | descriptive | deck on reciprocal rank fusion one over k plus rank with bm25 | type=.pptx,.ppt (strict_preferred); topic: reciprocal rank fusion over k plus rank bm25 |  | |
| claude-R0065 | descriptive | home network slides static ip router firmware | type=.pptx,.ppt (strict_preferred); topic: home network static ip router firmware |  | |
| claude-R0067 | descriptive | fasttext subword embeddings presentation | type=.pptx,.ppt (strict_preferred); topic: fasttext subword embeddings |  | |
| claude-R0068 | descriptive | tax regimes comparison deck refund status | type=.pptx,.ppt (strict_preferred); topic: tax regimes comparison refund status |  | |
| chatgpt-R0003 | explicit_restrictive | only PowerPoint presentations about sourdough stretch and folds | type=.pptx,.ppt (hard); topic: sourdough stretch folds | hard constraint (excludes files) | |
| chatgpt-R0007 | explicit_restrictive | Raft joint consensus only Word documents | type=.docx,.doc (hard); topic: raft joint consensus | hard constraint (excludes files) | |
| chatgpt-R0016 | explicit_restrictive | ext:md system design load balancing and sharding | type=.md (hard); topic: system design load balancing sharding | hard constraint (excludes files) | |
| chatgpt-R0018 | explicit_restrictive | type:pdf Java dependency injection equals hashCode | type=.pdf (hard); topic: java dependency injection equals hashcode | hard constraint (excludes files) | |
| claude-R0005 | explicit_restrictive | guest network static ip printer NAS ext:txt | type=.txt (hard); topic: guest network static ip printer nas | hard constraint (excludes files) | |
| claude-R0007 | explicit_restrictive | raft joint consensus membership changes type:docx | type=.docx,.doc (hard); topic: raft joint consensus membership changes | hard constraint (excludes files) | |
| claude-R0009 | explicit_restrictive | sourdough 75% hydration open crumb .docx only | type=.docx,.doc (hard); topic: sourdough 75 hydration crumb | hard constraint (excludes files) | |
| claude-R0010 | explicit_restrictive | only txt files: upper lower split squats deadlifts bench | type=.txt (hard); topic: upper lower split squats deadlifts bench | hard constraint (excludes files) | |
| chatgpt-R0216 | folder | PDF OCR and column reading order in college projects folder | type=.pdf (strict_preferred); folder=college projects (strict_preferred); topic: ocr column reading order |  | |
| chatgpt-R0220 | folder | B-tree node splits in Desktop folder | folder=desktop (strict_preferred); topic: b-tree node splits |  | |
| chatgpt-R0222 | folder | Tokyo four days and Fushimi Inari in Travel folder | folder=travel (strict_preferred); topic: tokyo four days fushimi inari |  | |
| chatgpt-R0225 | folder | 50 30 20 budget rule in financial records folder | folder=financial records (strict_preferred); topic: 50 30 20 budget rule |  | |
| claude-R0216 | folder | OCR scanned pdf parsing in college projects folder | folder=college projects (strict_preferred); ambiguous: pdf; topic: ocr scanned pdf parsing |  | |
| claude-R0225 | folder | 50/30/20 budget rule in financial records | folder=financial records (strict_preferred); topic: 50 30 20 budget rule |  | |
| claude-R0227 | folder | kalman predict step process noise in Robotics folder | folder=robotics (strict_preferred); topic: kalman predict step process noise |  | |
| claude-R0228 | folder | release checklist and slow code reviews in team syncs folder | folder=team syncs (strict_preferred); topic: release checklist slow code reviews |  | |
| chatgpt-R0178 | hedged | B-tree linked leaves and range scans, maybe a PDF | type=.pdf (soft); topic: b-tree linked leaves range scans |  | |
| chatgpt-R0183 | hedged | Java JDK JRE JVM differences, probably a PDF | type=.pdf (soft); topic: java jdk jre jvm differences |  | |
| chatgpt-R0188 | hedged | Java equals hashCode and dependency injection, perhaps a text file | type=.txt (soft); topic: java equals hashcode dependency injection |  | |
| chatgpt-R0192 | hedged | tax refund checklist, maybe saved as Markdown | type=.md (soft); topic: tax refund checklist |  | |
| chatgpt-R0193 | hedged | team sync blockers and owners, I think it was a Word document | type=.docx,.doc (soft); topic: team sync blockers owners |  | |
| claude-R0175 | hedged | sourdough starter feeding and overnight cold retard, docx i think | type=.docx,.doc (soft); topic: sourdough starter feeding overnight cold retard |  | |
| claude-R0182 | hedged | emergency fund and annual expenses divided by 12, markdown i guess | type=.md (soft); topic: emergency fund annual expenses divided 12 |  | |
| claude-R0183 | hedged | java interview questions jdk jre jvm, i think its a pdf | type=.pdf (soft); topic: java interview questions jdk jre jvm |  | |
| claude-R0184 | hedged | raft committed entries never lost, could be a pdf | type=.pdf (soft); topic: raft committed entries never lost |  | |
| claude-R0195 | hedged | system design interview prep with message queues, was it a ppt? | type=.pptx,.ppt (soft); topic: system design interview prep message queues |  | |
| chatgpt-R0271 | out_of_scope | B-tree indexng Word document clustered rows | type=.docx,.doc (strict_preferred); topic: b-tree indexng clustered rows | out-of-scope probe (negation or typo) | |
| chatgpt-R0275 | out_of_scope | team sync Word document release cheklist and slow reviews | type=.docx,.doc (strict_preferred); topic: team sync release cheklist slow reviews | out-of-scope probe (negation or typo) | |
| chatgpt-R0276 | out_of_scope | reciprocal rank fusoin Word document hybrid search | type=.docx,.doc (strict_preferred); topic: reciprocal rank fusoin hybrid | out-of-scope probe (negation or typo) | |
| claude-R0269 | out_of_scope | virtual memory paging page table frames, not the pdf | no constraints; topic: virtual memory paging page table frames not pdf | negation: no constraint; words stay topic; out-of-scope probe (negation or typo) | |
| claude-R0276 | out_of_scope | rrf bm25 dense hybrid fusion duplicate docs, not the pdf | no constraints; topic: rrf bm25 dense hybrid fusion duplicate not pdf | negation: no constraint; words stay topic; out-of-scope probe (negation or typo) | |
| claude-R0278 | out_of_scope | java intervew questions jdk jre jvm hashcode | no constraints; topic: java intervew questions jdk jre jvm hashcode | out-of-scope probe (negation or typo) | |
| chatgpt-R0115 | paraphrase | where are the daily hotel bookings and trains for the Nara visit | no constraints; topic: daily hotel bookings trains nara visit |  | |
| chatgpt-R0123 | paraphrase | how to sound confident with eye contact and pauses | no constraints; topic: sound confident eye contact pauses |  | |
| chatgpt-R0127 | paraphrase | that explanation of combining GPS and IMU readings and tuning noise | no constraints; topic: explanation combining gps imu readings tuning noise |  | |
| chatgpt-R0131 | paraphrase | how to estimate hidden state when the measurements are noisy | no constraints; topic: estimate hidden state when measurements noisy |  | |
| chatgpt-R0140 | paraphrase | the routine alternating upper and lower body with squats deadlifts and bench | no constraints; topic: routine alternating upper lower body squats deadlifts bench |  | |
| chatgpt-R0144 | paraphrase | how much money to keep for emergencies and divide between needs wants savings | no constraints; topic: much money keep emergencies divide between needs wants savings |  | |
| claude-R0115 | paraphrase | day by day plan with hotels and train times and the nara deer park | no constraints; topic: day day plan hotels train times nara deer park |  | |
| claude-R0123 | paraphrase | tips for giving a talk with a clear message people can repeat back | no constraints; topic: tips giving talk clear message people repeat back |  | |
| claude-R0125 | paraphrase | when do i pay the advance tax instalments and how do i check my refund | no constraints; topic: when pay advance tax instalments check refund |  | |
| claude-R0127 | paraphrase | fusing GPS and IMU data, tuning the noise covariances | no constraints; topic: fusing gps imu data tuning noise covariances |  | |
| claude-R0131 | paraphrase | estimating hidden state from noisy measurements, the extended version for nonlinear models | no constraints; topic: estimating hidden state noisy measurements extended version nonlinear models |  | |
| claude-R0133 | paraphrase | the weekly meeting moved to thursday for the holiday, release checklist before demo | no constraints; topic: weekly meeting moved thursday holiday release checklist before demo |  | |
| chatgpt-R0023 | plain_explicit | text file about spam classification and class imbalance | type=.txt (strict_preferred); topic: spam classification class imbalance |  | |
| chatgpt-R0026 | plain_explicit | Japan Rail Pass and Nara day trip PDF | type=.pdf (strict_preferred); topic: japan rail pass nara day trip |  | |
| chatgpt-R0032 | plain_explicit | B-tree PowerPoint on range scans and read write costs | type=.pptx,.ppt (strict_preferred); topic: b-tree range scans read write costs |  | |
| chatgpt-R0039 | plain_explicit | PowerPoint presentation on sourdough overnight cold retarding | type=.pptx,.ppt (strict_preferred); topic: sourdough overnight cold retarding |  | |
| chatgpt-R0040 | plain_explicit | Kalman filters PowerPoint about prediction and noise covariance | type=.pptx,.ppt (strict_preferred); topic: kalman filters prediction noise covariance |  | |
| chatgpt-R0046 | plain_explicit | home mesh router Word document with firmware updates | type=.docx,.doc (strict_preferred); topic: home mesh router firmware updates |  | |
| claude-R0027 | plain_explicit | markdown syntax word doc headings emphasis links | type=.docx,.doc (strict_preferred); ambiguous: markdown; topic: markdown syntax headings emphasis links |  | |
| claude-R0029 | plain_explicit | b-tree indexing pdf, B+ tree leaves for range scans | type=.pdf (strict_preferred); topic: b-tree indexing b+ tree leaves range scans |  | |
| claude-R0033 | plain_explicit | raft word doc majority replication joint consensus | type=.docx,.doc (strict_preferred); topic: raft majority replication joint consensus |  | |
| claude-R0034 | plain_explicit | the word document on tokenisation, lowercasing and bag of words baseline | type=.docx,.doc (strict_preferred); topic: tokenisation lowercasing bag words baseline |  | |
| claude-R0045 | plain_explicit | training plan pdf upper lower days rest days | type=.pdf (strict_preferred); topic: training plan upper lower days rest days |  | |
| claude-R0047 | plain_explicit | presentation skills pdf eye contact one idea per slide | type=.pdf (strict_preferred); ambiguous: presentation; topic: presentation skills eye contact idea per slide |  | |
| chatgpt-R0148 | pure_topical | reciprocal rank fusion | no constraints; topic: reciprocal rank fusion |  | |
| chatgpt-R0156 | pure_topical | interview questions Java | no constraints; topic: interview questions java |  | |
| chatgpt-R0157 | pure_topical | monthly budget planning | no constraints; topic: monthly budget planning |  | |
| chatgpt-R0163 | pure_topical | income tax filing | no constraints; topic: income tax filing |  | |
| chatgpt-R0170 | pure_topical | monthly budget planning | no constraints; topic: monthly budget planning |  | |
| chatgpt-R0172 | pure_topical | meeting notes team sync | no constraints; topic: meeting team sync |  | |
| claude-R0148 | pure_topical | rank fusion reciprocal | no constraints; topic: rank fusion reciprocal |  | |
| claude-R0151 | pure_topical | budget planning monthly | no constraints; topic: budget planning monthly |  | |
| claude-R0154 | pure_topical | RRF reciprocal rank fusion | no constraints; topic: rrf reciprocal rank fusion |  | |
| claude-R0171 | pure_topical | RRF fusion | no constraints; topic: rrf fusion |  | |
| chatgpt-R0235 | quotes_identity | Word_embeddings_draft.pptx | no constraints; topic:  |  | |
| chatgpt-R0243 | quotes_identity | sourdough starter "the quiet glacier trick" | no constraints; topic: sourdough starter |  | |
| chatgpt-R0246 | quotes_identity | strength training "the northern lantern checklist" | no constraints; topic: strength training |  | |
| chatgpt-R0249 | quotes_identity | PDF440_summary.pdf | no constraints; topic:  |  | |
| claude-R0232 | quotes_identity | Kalman filters checklist.pptx | no constraints; topic: kalman filters |  | |
| claude-R0243 | quotes_identity | Sourdough baking reference.pdf | no constraints; topic: sourdough baking |  | |
| claude-R0244 | quotes_identity | where did i write "the crimson bridge principle" | no constraints; topic: write |  | |
| chatgpt-R0196 | temporal | presentation rehearsal file created over a year ago and edited last week | modified=2026-11-16,2026-11-22 (strict_preferred); ambiguous: presentation; topic: presentation rehearsal over year | vague time 'over a year ago': no window (D-010) | |
| chatgpt-R0199 | temporal | sourdough hydration file created earlier this week | created=2026-11-23,2026-11-26 (strict_preferred); topic: sourdough hydration |  | |
| chatgpt-R0208 | temporal | tax regime comparison created over a year ago, edited last week | modified=2026-11-16,2026-11-22 (strict_preferred); topic: tax regime comparison over year | vague time 'over a year ago': no window (D-010) | |
| chatgpt-R0210 | temporal | sourdough starter feeding file created in March this year | created=2026-03-01,2026-03-31 (strict_preferred); topic: sourdough starter feeding |  | |
| claude-R0196 | temporal | old presentation tips file about answering questions calmly, last edited last week | modified=2026-11-16,2026-11-22 (strict_preferred); ambiguous: presentation; topic: old presentation tips answering questions calmly last |  | |
| claude-R0200 | temporal | transformer attention positional encodings, made this week | created=2026-11-23,2026-11-26 (strict_preferred); topic: transformer attention positional encodings |  | |
| claude-R0201 | temporal | tax checklist with salary statements and advance tax, made last week | created=2026-11-16,2026-11-22 (strict_preferred); topic: tax checklist salary statements advance tax |  | |
| claude-R0213 | temporal | team sync notes from earlier this week blockers owners | created=2026-11-23,2026-11-26 (strict_preferred); topic: team sync blockers owners |  | |
