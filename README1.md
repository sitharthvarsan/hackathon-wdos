WDOS — COMPLETE TECHNICAL TRANSFER 

The One-Sentence Philosophy
Every number in WDOS is produced by deterministic math. Every word is produced by an LLM. The two halves never mix. This is what makes it a Responsible AI system.

Keep that sentence in your head. Every design decision traces back to it.

M1 — TRUST ENGINE
1. Business Purpose
The business pain point:

Imagine you have 8 Excel files. Each was created by a different team over 3 years. One has 1,042 employees. One has 128,000 timesheet rows. One has 293 pipeline demands. They all use slightly different IDs, date formats, spelling variants. No one knows which file to trust.

If you build a recommender on top of dirty data, your recommendations are wrong. Worse — you will not know they are wrong. A manager will make a hiring decision based on a corrupted FTE percentage. A COE that says "Delivery" for 354 employees is meaningless.

The Trust Engine solves this by being the single data gate. Every other module in WDOS calls engine.get("employee") — never the raw file. The Trust Engine is the only module allowed to read CSV and Excel. Everything downstream works on clean, validated, parquet-cached data.

Who uses it: Every other module. No exceptions. This is enforced by architecture — there is no import path from raw files to any intelligence layer.

Why Excel cannot solve it: Excel has no concept of validation severity, idempotent loading, cross-dataset referential integrity, or parquet serialisation. You cannot version-control validation logic in a formula.

2. Input Data — The 8 Source Files
Key	File	Rows	What it is
employee	01. employee_details.csv	1,042	Master employee roster
project	02. project_details.csv	~400	Every project ever run
allocation	03. Project_Allocation_Details.csv	~3,000	Who works on what at what FTE%
timesheet	04. timesheet_details_2026.csv	128,000+	Hours logged per task
skill	05. Skill_Data.xlsx	~8,000	Sub-skill scores per employee
competency	06. Competency_Details.xlsx	~500	Competency framework reference
pipeline	07. Pipeline_Details.xlsx	293	Open resourcing demands
wsr	09. Project_Weekly_Status_Details.csv	71,205	Weekly status per project
Why are these 8 files the minimum set?

Employee alone tells you WHO exists. It does not tell you what they can do (need skill) or how busy they are (need allocation + timesheet).
Allocation alone tells you formal commitments. It does not tell you actual hours worked (need timesheet). A person can be formally allocated but billing zero hours — that is a shadow resource.
Pipeline tells you WHAT is coming. Without allocation + supply, you cannot answer "can we take this on?"
WSR tells you HOW projects are performing. Without it, you cannot compute delivery health or identify at-risk projects.
3. Feature Engineering — The Critical Business Rules
There are 4 business rules baked into loading that you must understand deeply.

Rule 1: BAU Filtering — THE most important rule

BAU = Business As Usual. These are internal activities: company meetings, admin, bench time, training, overhead allocations. They are coded as project_type = "BAU Activity" in the project table.

Why is this the most important rule? Because if you include BAU allocations in utilisation calculations, every employee appears to be at 100% allocation at all times — even people sitting on the bench with no client work. The system would report zero bench employees. Every recommendation would be wrong.

The code:


BAU_PROJECT_TYPE: Final[str] = "BAU Activity"
In supply_intelligence.py:


current_non_bau = alloc_df[
    alloc_df["is_current"].fillna(False)
    & ~alloc_df["is_bau"].fillna(False)
].copy()
is_bau flag is joined onto allocation from the project table by the loader. If project_type == "BAU Activity" then is_bau = True. This row is then excluded from all supply calculations.

Rule 2: Sentinel Date Detection

Some allocations are for Managed Services contracts that are open-ended. Their end dates are set to 2030-12-31 or 2035-12-31 as a placeholder — not a real end date. If you used these in "when does this person free up?" calculations, you would say everyone on managed services is locked until 2030. That is wrong.


SENTINEL_END_DATES: Final[frozenset[str]] = frozenset({
    "2030-12-31", "2030-09-30", "2035-12-31",
})
These dates are detected during loading and excluded from release-date calculations.

Rule 3: is_current Detection

An employee has allocations to projects from 2 years ago and allocations to ongoing projects. The only allocations that matter for capacity are current ones — where the project is active today. The loader filters using end_date >= today OR end_date is sentinel.

Rule 4: WSR Project ID Normalisation

The WSR file uses hyphenated IDs: CLIENT_NNN-NNN. The project table uses underscores: CLIENT_NNN_NNN. Without normalisation, the join produces zero matches. The loader replaces - with _ in WSR project IDs.


WSR_PID_FIX: Final[bool] = True
4. Mathematics — Validation Severity
The Trust Engine classifies every data issue on a 5-level scale. The scale is not arbitrary — it maps to business decision impact.

Severity	Definition	Example	Business Impact
CRITICAL	Data cannot be trusted at all	Duplicate project IDs	Join produces Cartesian explosion
HIGH	Significant gaps that affect outputs	Blank employee IDs	These people are invisible to the engine
MEDIUM	Minor gaps, outputs still usable	Missing location	COE breakdown is fine
LOW	Cosmetic	Trailing whitespace	No impact
INFO	Informational	% of timesheet rows with NULL billable flag	Disclose but no action
The one CRITICAL issue in your data: Duplicate project_id values in project_details.csv. When you join allocation to project on project_id, a duplicate causes Cartesian multiplication — one allocation row becomes multiple rows, inflating FTE percentages. The Trust Engine flags this and deduplicates before joining.

The 5 HIGH issues:

Blank employee_id rows in allocation — those employees are invisible
is_billable flag is NULL for all timesheet rows — billability cannot be computed
Missing deal stage in pipeline — probability prior cannot be assigned
COE missing for 756/1042 employees in skill data — triggers 3-layer inference
WSR week_start_date column is date-time corrupt (Excel MM:SS export bug) — excluded from temporal analysis
5. Algorithm — Load Order and Why It Matters
The Trust Engine loads in this exact sequence:


1. employee  (no dependencies)
2. project   (no dependencies)
3. allocation (depends on project for BAU flag join; depends on employee for ID validation)
4. timesheet (no dependencies)
5. skill     (depends on employee for ID cross-check)
6. competency (no dependencies)
7. pipeline  (no dependencies)
8. wsr       (depends on project for ID validation)
This order is not accidental. allocation must come after project because the BAU flag is derived from the project table. skill must come after employee so the validator can flag skill records for employees that do not exist in the master roster.

Idempotency: The second call to load_and_validate() returns cached results immediately. This is critical for Streamlit because Streamlit re-runs the entire script on every user interaction. Without idempotency, the system would re-load 128,000 rows on every button click.

Time Complexity: O(n) per dataset where n = number of rows. The most expensive operation is the parquet write. Total boot time is approximately 14 seconds on first load.

Space Complexity: All 8 datasets held in memory as DataFrames. Peak memory is approximately 400MB.

6. Implementation — Key Code Walk-Through
The TrustEngine class:


class TrustEngine:
    def __init__(self):
        self._data: dict[str, pd.DataFrame] = {}   # name → clean DataFrame
        self._reports: dict[str, DatasetReport] = {} # name → quality report
        self._loaded = False                          # idempotency flag
Three attributes. _data is the validated data store. _reports is the audit trail. _loaded prevents double-loading.

The get() method:


def get(self, name: str) -> pd.DataFrame:
    if not self._loaded:
        raise DataNotLoadedError(f"TrustEngine.get('{name}')")
    return self._data[name]
If you call get() before load_and_validate(), you get a DataNotLoadedError. This is an intentional fail-fast design — downstream modules can never silently receive empty data.

The _write_parquet() method:

After validation, every DataFrame is written to data/validated/*.parquet. Why parquet?

Schema preservation. Parquet stores column types. A CSV date column loaded as string in one session loads as date in a parquet-backed session. This eliminates type-mismatch bugs.
Speed. Parquet reads are 5–10× faster than CSV for columnar access patterns.
Compression. Parquet uses Snappy compression by default. The 128,000-row timesheet fits in ~3MB instead of 25MB CSV.
7. Example — Real Validation Run
When you boot the system, the log shows:


[EMPLOYEE]  1042 rows | CRITICAL=0 HIGH=0 MEDIUM=2 INFO=1
[PROJECT]   400  rows | CRITICAL=1 HIGH=0 MEDIUM=1 INFO=0
[ALLOCATION] 3200 rows | CRITICAL=0 HIGH=1 MEDIUM=0 INFO=0
[SKILL]     8247 rows | CRITICAL=0 HIGH=2 MEDIUM=0 INFO=0
[PIPELINE]  293  rows | CRITICAL=0 HIGH=2 MEDIUM=1 INFO=0
The CRITICAL on PROJECT is the duplicate project IDs. The system still continues — it deduplicates and proceeds. If a loader raised an exception, it would propagate with logger.error("FATAL:...") and re-raise, halting boot.

8. Business Output
The Trust Engine produces:

8 validated DataFrames — accessible via engine.get(name)
8 quality reports — written to data/validated/reports/ as JSON
8 parquet files — written to data/validated/
The quality reports are shown in the Executive Dashboard as the Data Fingerprint section, so stakeholders can see exactly what data quality issues exist before trusting the recommendations.

9. Limitations
Assumes static data. There is no incremental load — every boot re-reads all 8 files from disk. A production system would use a change-data-capture pattern.
BAU flag is binary. A project is either BAU or not. There is no concept of partially-BAU projects.
Timesheet date is fully corrupt. The entire temporal dimension of timesheet data is unusable. All timesheet analysis is therefore non-temporal (total hours, not hours over time).
No schema versioning. If a CSV column is renamed, the loader fails silently with a wrong column name. A production system would use Great Expectations or Pandera for schema contracts.
10. Questions
Senior Engineer: "Why write to parquet instead of keeping everything in memory?" — Because Streamlit runs in a separate process per session. Without parquet, each new browser session re-reads all 8 raw files. With parquet, the second session reads cached validated data in ~2 seconds instead of 14.

Architect: "What is the trust boundary?" — The Trust Engine is the trust boundary. Above the boundary: raw, untrusted files. Below the boundary: clean, validated DataFrames. No module below the boundary ever reads a raw file.

Judge: "What data quality issues did you find and how did you handle them?" — 1 CRITICAL (duplicate project IDs — deduplicated), 5 HIGH (blank employee IDs flagged, NULL billable flag disclosed, missing deal stages use probability priors, COE gaps trigger 3-layer inference, WSR date column excluded from temporal analysis).

Business: "Why does the system take 14 seconds to start?" — It is reading and validating 130,000+ rows across 8 files, building 3 NLP indexes (S-matrix, TF-IDF, MiniLM), and writing 8 parquet files. Subsequent pages load in under 1 second from cache.

M2 — SKILL INTELLIGENCE
1. Business Purpose
The business pain point:

JMAN has 293 open demands. Each demand specifies skills like "Python, Spark, dbt" or "Power BI, DAX, ETL". JMAN has 1,042 employees. Some have been formally assessed — they have scores on record for specific sub-skills. Most have not.

How do you match "I need someone who knows Spark" to 1,042 employees, where only 286 have any skill data? If you match only assessed employees, you have a pool of 286 — and you miss 756 eligible people. If you match everyone without skill data, you have no signal on quality.

The Skill Intelligence module solves this with a 3-layer matching architecture and a dual-track scoring system.

2. Input Data
skill.parquet — columns: employee_id, subskill (e.g., "Apache Spark"), score (0–5), coe
This covers exactly 286 employees out of 1,042
281 unique sub-skills in the assessed vocabulary
3. Feature Engineering — The S-Matrix
The core data structure is the S-matrix (Skills Matrix).

How it is built:


pivot = dedup.pivot_table(
    index="employee_id",
    columns="subskill",
    values="score",
    aggfunc="max",
).fillna(0)
S = pivot.values.astype(np.float32)
You take the raw skill records (employee_id, subskill, score) and pivot them into a 2D matrix where:

Each row is one employee
Each column is one sub-skill
Each cell is the employee's score for that sub-skill (0 if not assessed)
Final shape: 286 × 281
This is a sparse matrix — most cells are zero. An employee who knows 5 skills out of 281 has 276 zeros. The sparsity is deliberately exploited: zero means "not assessed" not "zero ability". Track B handles the unassessed.

The COE Average Matrix:

For each Centre of Excellence, compute the average score across all assessed employees in that COE for every sub-skill:


coe_pivot = (
    skill_df.groupby(["coe", "subskill"])["score"]
    .mean()
    .reset_index()
    .pivot_table(index="coe", columns="subskill", aggfunc="mean")
    .fillna(0)
)
Shape: N_COE × 281. This becomes the surrogate for Track B employees.

4. Mathematics — Every Equation
Track A vs Track B
Track A: Employee has a row in the S-matrix. We use their actual scores.
Track B: Employee has no skill data. We use their COE's average vector.

The division exists because without it, 756 employees score exactly zero on every demand — they become invisible to the recommender. A Track B employee with "Data Engineering" COE gets the average score of all assessed Data Engineers. This is not as strong a signal as a personal assessment, but it is not zero.

Layer 1 — Exact Match
Business meaning: The required skill exactly matches a sub-skill name in the vocabulary.

Algorithm:


skill s in demand required_skills
  → lowercase and strip s
  → if s in subskill_names_list:
      return emp_row[index_of_s]
Mathematics:

score_L1(employee, skill) = S[i][j]

where i is the row index for this employee, j is the column index for this sub-skill.

Score is the raw assessment value from 0 to 5. No transformation.

When it triggers: "python" in demand → "Python" in vocabulary → direct lookup.

Layer 2 — TF-IDF Cosine Similarity (Fuzzy Lexical)
Business meaning: The required skill name doesn't exactly match a sub-skill name, but is textually similar. "apache spark" should find "Spark". "machine learning" should find "Machine Learning".

What is TF-IDF?

TF-IDF stands for Term Frequency-Inverse Document Frequency. Here, each "document" is a sub-skill name. The "vocabulary" is character n-grams (sequences of 2–4 characters).

Why character n-grams instead of word tokens? Because skill names are short strings. "Spark" has only one word. Character-level analysis captures partial matches: "Spar" in "Spark" matches "Spar" in "ApacheSpark". Word tokens would not help here.

Building the TF-IDF index:


vec = TfidfVectorizer(
    analyzer="char_wb",
    ngram_range=(2, 4),
    min_df=1,
    max_features=50_000,
)
tfidf_matrix = vec.fit_transform(subskills)
char_wb pads each word with spaces before extracting character n-grams. For "Python":  P,  Py,  Pyt, Py, Pyt, Pyth, etc.

tfidf_matrix shape: 281 × 50,000 (281 sub-skills, up to 50,000 character n-gram features).

The cosine similarity computation:


query_vec = vec.transform([skill])          # shape: (1, 50000)
sims = cosine_similarity(query_vec, tfidf_matrix).flatten()  # shape: (281,)
Cosine similarity derivation:

Given two vectors A and B:


cosine(A, B) = (A · B) / (||A|| × ||B||)
Where:

A · B = dot product (sum of element-wise products)
||A|| = L2 norm (square root of sum of squares)
The result is between -1 and 1. For TF-IDF vectors (all non-negative), the range is 0 to 1.

Why cosine instead of Euclidean distance?

Euclidean distance is sensitive to vector length. A sub-skill with many character n-grams would appear more distant from everything just because it has more terms. Cosine similarity normalises by length, so it measures the angle between vectors, not their magnitude. This means "machine learning" is measured by what fraction of its character n-grams overlap with the query, regardless of how long each string is.

Interpolation to employee score:


raw_score = float(emp_row[best_idx])
return raw_score * best_sim
If the best TF-IDF match has similarity 0.72, and the employee's score for that matched sub-skill is 4.5, then:

score_L2 = 4.5 × 0.72 = 3.24

This interpolation is the key insight: the similarity score acts as a confidence weight on the employee's actual assessed proficiency. If the match is uncertain, we discount the raw score.

Threshold: TFIDF_SIMILARITY_THRESHOLD = 0.40. If the best match is below 0.40, Layer 2 returns None and we fall through to Layer 3.

Layer 3 — MiniLM Semantic Embeddings
Business meaning: The required skill is semantically related but textually very different. "forecasting" should match "time series analysis". "cloud infrastructure" should match "AWS DevOps". Character n-grams cannot capture semantic relationships.

What is MiniLM?

MiniLM is a distilled version of BERT, a large language model trained on English text. all-MiniLM-L6-v2 is a sentence-transformer model that maps any text string to a 384-dimensional vector such that semantically similar strings are close in that vector space.

Embedding the sub-skill vocabulary:


model = SentenceTransformer("all-MiniLM-L6-v2")
embeddings = model.encode(
    subskills, normalize_embeddings=True, show_progress_bar=False
)  # shape: (281, 384)
Each of the 281 sub-skill names is encoded into a 384-dimensional normalised vector. normalize_embeddings=True ensures each vector has L2 norm = 1.

Query encoding and similarity:


query_emb = model.encode([skill], normalize_embeddings=True)  # shape: (1, 384)
sims = (embeddings @ query_emb.T).flatten()                   # shape: (281,)
Because both embeddings and query_emb are L2-normalised, the matrix multiplication embeddings @ query_emb.T is equivalent to cosine similarity. This is a standard optimisation: normalise once during encoding, then dot product at query time is O(n×d) instead of O(n×d) + O(n) norms.

The 0.80 discount:


return raw_score * best_sim * MINILM_CONFIDENCE_DISCOUNT  # 0.80
Why 0.80? Because semantic matches are less certain than lexical matches. If MiniLM says "machine learning" semantically resembles "Random Forest Modelling" with similarity 0.82, we believe it — but it might be a false positive. The 0.80 discount signals "uncertain but possible" and ensures semantically-matched employees are ranked slightly below lexically-matched employees with equal proficiency.

Threshold: MINILM_SIMILARITY_THRESHOLD = 0.60. Tighter than TF-IDF because semantic embeddings can find spurious matches below 0.60.

The Multi-Skill Average
For a demand requiring skills [s1, s2, s3]:


score_per_skill[s1] = max(Layer1, Layer2, Layer3) for s1
score_per_skill[s2] = max(Layer1, Layer2, Layer3) for s2
score_per_skill[s3] = max(Layer1, Layer2, Layer3) for s3
raw_avg = mean(score_per_skill)
final_score = min(1.0, raw_avg / 5.0)
Why divide by 5.0? The S-matrix values are in range 0–5. The Decision Engine expects all inputs in range 0–1. Dividing by 5.0 normalises: a perfect assessment score of 5 becomes 1.0.

Why average, not minimum? Minimum punishes employees for having one weak skill. Average rewards breadth. A person who scores 4, 4, 2 on three skills (average 3.33 → 0.667) is more valuable than a person who scores 5, 0, 0 (minimum 0).

5. Example — Full Walk-Through
Demand requires: ["python", "apache spark", "machine learning"]

Employee EMP917 has these skill records:

Python → 4.0
Spark → 3.5
Skill s1 = "python":

Layer 1: "python" in vocabulary? Yes → score = 4.0 ✓
Skill s2 = "apache spark":

Layer 1: "apache spark" in vocabulary? No
Layer 2: TF-IDF query "apache spark" → best match = "Spark" with similarity 0.68 → score = 3.5 × 0.68 = 2.38 ✓
Skill s3 = "machine learning":

Layer 1: No
Layer 2: Best TF-IDF match = "Machine Learning" with similarity 0.89 → But wait — "Machine Learning" IS in vocabulary directly. Why didn't Layer 1 catch it?
Layer 1 checks exact lowercase match: "machine learning" vs "machine learning" → YES, it would match if spelled identically. Assume here it is "ML" in the vocabulary → no match.
Layer 2: TF-IDF similarity to "Machine Learning" = 0.71 → employee score for "Machine Learning" = 0 (not assessed) → 0 × 0.71 = 0
Layer 3: MiniLM encodes "machine learning" and "ML Modelling" → semantic similarity = 0.78 → employee has "ML Modelling" score 3.0 → 3.0 × 0.78 × 0.80 = 1.872
Multi-skill average:


raw_avg = (4.0 + 2.38 + 1.872) / 3 = 2.751
skill_score = min(1.0, 2.751 / 5.0) = 0.550
This employee scores 0.550 on skill fit. Track A. Goes into the Decision Engine.

6. Limitations
The S-matrix has 756 zeros in the employee dimension — a fundamental data gap, not a system limitation.
MiniLM is a 22MB model loaded on first use. If the package is unavailable, Layer 3 is silently disabled and Layer 2 becomes the final fallback.
The 0.80 semantic discount is a business prior, not calibrated on historical outcomes.
Sub-skill vocabulary is fixed at training time. New skills emerging after data freeze are not in the vocabulary.
M3 — DEMAND INTELLIGENCE
1. Business Purpose
Raw pipeline data is a list of HubSpot deals. It has no concept of urgency, priority, or actionability. A resource manager looking at 293 rows does not know which one to action first. Demand Intelligence transforms those 293 rows into a prioritised, structured catalog with confidence tiers, overdue detection, and data confidence scoring.

2. The 3-Tier Confidence Model
This is the most important concept in Demand Intelligence.

Every demand is classified into one of three tiers based on the deal stage:

Tier	Deal Stage	Business Meaning	Probability
CONFIRMED	SOW Confirmed, Signed	Legal commitment. Contract is signed. Failure to staff = breach	0.95
HIGH	Deal Won, SOW Pending Signature, SOW with Customer	Commercial agreement exists but paperwork not complete	0.70–0.80
PROBABILISTIC	Propose & Negotiate, Build the Proposition, Make it Real, etc.	Pipeline opportunity — may or may not convert	0.30–0.65
Why this tier system matters:

The action queue in the Decision Hub shows CONFIRMED demands at the top. These are not "nice to plan for" — they are legal obligations. If a CONFIRMED demand has no assigned employee past its start date, JMAN is in breach of contract. Every day of delay is revenue at risk and potential relationship damage.

The probability priors (from settings.py):


DEMAND_PROBABILITY_PRIOR = {
    "SOW Confirmed":         0.95,
    "Deal Won":              0.80,
    "SOW Pending Signature": 0.75,
    "SOW with Customer":     0.70,
    "Propose & Negotiate":   0.65,
    "Build the Proposition": 0.55,
    "Make it Real":          0.50,
    "Opportunity Inception": 0.30,
}
These are business priors — expert judgement from the commercial team about typical conversion rates at each stage. They are not statistically calibrated win rates. This is explicitly disclosed in settings.py:

"These are BUSINESS PRIORS — not calibrated win rates."

3. Overdue Detection

is_overdue = (
    start_date is not None
    and start_date < today
    and confidence_tier != "CONFIRMED"
)
Why exclude CONFIRMED from overdue? CONFIRMED demands are already in the most urgent bucket. Marking them overdue as well would double-count the urgency. The separation matters for the RIS demand health calculation.

Real numbers from your data:

74 demands have a start date in the past
These 74 overdue demands apply constant pressure on the h_demand component of RIS
4. Action Queue Sorting

def sort_key(d: DemandRecord) -> tuple:
    tier_rank = {"CONFIRMED": 0, "HIGH": 1, "PROBABILISTIC": 2}[d.confidence_tier]
    overdue_rank = 0 if d.is_overdue else 1
    prob_rank = -d.probability
    return (tier_rank, overdue_rank, prob_rank)
Tuple sorting in Python is lexicographic: it compares the first element, then the second only if the first is equal, then the third. So:

Priority order:

CONFIRMED demands always first (tier_rank = 0 < 1 < 2)
Within CONFIRMED, overdue ones first (overdue_rank = 0 < 1)
Within same tier and overdue-status, highest probability first (prob_rank = -probability, so most negative = highest probability)
5. Data Confidence Scoring
Each DemandRecord has a data_confidence attribute: HIGH, MEDIUM, or LOW. This is independent of recommendation confidence. It measures the completeness of the demand record itself:

HIGH: all key fields present (skillset, start date, FTE, client, COE)
MEDIUM: most fields present, one or two gaps
LOW: multiple missing fields
This propagates to the Recommendations sheet — a LOW data confidence demand tells the resource manager "we produced a recommendation, but the demand spec is incomplete — validate before acting."

6. Example
DEMAND_0031 for client "Mcd":

deal_stage = "SOW Confirmed" → CONFIRMED
probability = 0.95
start_date = 2025-03-15 (today is 2026-06-28 → overdue = True? No — confidence_tier is CONFIRMED so overdue is False)
fte_required = 100.0
required_coe = "Unknown" (data gap — pipeline has no clean COE field)
required_skills = ("data analytics", "power bi", "sql") (parsed from skillset text)
data_confidence = "HIGH"
This demand is Priority 1 in the action queue.

M4 — DECISION ENGINE
1. Business Purpose
This is the recommender. Given a demand, it scores every eligible employee and produces a ranked shortlist with a full evidence trail for each recommendation.

Why not just match by COE? A "Data Engineer" demand might be best filled by a Full Stack developer who has Python and Spark skills. COE alone misses cross-COE talent. You need multi-criteria scoring.

Why not use a machine learning model? No labelled training data exists. There are no historical examples of "this employee was assigned to this demand and it was successful." Without training data, you cannot calibrate a model. The composite score is designed by domain experts and produces transparent, auditable results.

2. The Composite Score — Deriving Every Weight

composite = (
    skill_match  × 0.35
  + coe_match    × 0.25
  + grade_match  × 0.20
  + availability × 0.15
  + history      × 0.05
) × fragmentation_penalty × at_risk_penalty
Assertion in code:


assert abs(sum(SCORING_WEIGHTS.values()) - 1.0) < 1e-9, "Scoring weights must sum to 1.0"
This is a runtime assertion that the weights are a valid probability distribution. If someone edits settings.py and the weights no longer sum to 1.0, the system fails at boot.

Why do the weights sum to 1.0?

The weights define how much each factor contributes to the final score. If they sum to 1.0, then the composite score is itself bounded between 0.0 and 1.0 (assuming all factors are in [0, 1]). This makes the composite score interpretable: 0.85 means "very strong match", 0.30 means "weak match."

Now let us derive each weight:

Skill Match = 0.35 (the largest weight) — Skills are the primary determinant of whether someone can do the work. A Data Science demand cannot be staffed by someone with zero data science skills regardless of seniority or availability. Skill match must dominate.

COE Match = 0.25 — COE (Centre of Excellence) is the practice area. Matching COE ensures the employee has the right professional development context and community. However, cross-COE mobility is real — a strong Full Stack developer can contribute to a Data Engineering project. So COE match is secondary to skill match.

Grade Match = 0.20 — Grade (seniority) affects price, management ratio, and what work the person can do unsupervised. A Principal billing at £900/day on a role that requires an Associate billing at £400/day is an expensive mismatch. But an over-senior employee is better than an under-senior one, so grade is a soft signal rather than a hard block.

Availability = 0.15 — An excellent skill-COE-grade match who is at 95% allocation cannot take a 100% FTE demand. Availability matters, but a slightly less available person who is significantly more skilled can still be preferred. This is why availability has weight 0.15, not 0.35.

History = 0.05 — Delivery history (has this employee delivered successfully for this client before?) is theoretically important but currently a placeholder (Decision Memory is partially implemented). It is included at 0.05 to signal the design intent without inflating scores when data is absent.

3. The Grade Score — Exact Formula

@staticmethod
def _grade_score(employee_tier: int, required_min: int) -> float:
    if employee_tier < 0:
        return 0.3   # Unknown grade
    if employee_tier < required_min:
        return 0.0   # Hard block (already excluded above)
    diff = employee_tier - required_min
    return max(0.40, 1.0 - diff * 0.15)
Grade tiers (from settings.py):

Grade	Tier
Intern / Trainee	0
Software Engineer / Solutions Enabler	1
Senior Engineer / Associate Consultant	2
Consultant	3
Senior Consultant	4
Manager	5
Principal / TSA	6
Associate Partner	7
Partner	8
Grade proximity score derivation:

If the demand requires minimum grade 3 (Consultant), and the employee is:

Grade 3: diff = 0 → score = 1.0 - 0 × 0.15 = 1.0 (perfect match)
Grade 4: diff = 1 → score = 1.0 - 1 × 0.15 = 0.85 (slight over-seniority)
Grade 5: diff = 2 → score = 1.0 - 2 × 0.15 = 0.70
Grade 6: diff = 3 → score = max(0.40, 1.0 - 3 × 0.15) = 0.55
Grade 8: diff = 5 → score = max(0.40, 1.0 - 5 × 0.15) = max(0.40, 0.25) = 0.40
Why penalise over-seniority? A Partner billing at £1,200/day doing Consultant-level work at £400/day is economically wasteful and professionally unsatisfying for the employee. The descending score reflects this inefficiency.

Why floor at 0.40? Even a grossly over-senior employee is better than having no one. A Partner can do the work. The floor prevents the score from reaching zero for mismatch-direction (over-senior), since zero means "cannot do the job at all."

The Grade Hard Block:


if demand.required_grade_min > 0 and emp.grade_tier >= 0:
    if emp.grade_tier < demand.required_grade_min:
        return None   # Returns None = excluded entirely from results
If a demand requires minimum Grade 4 and the employee is Grade 2, the employee is excluded. The grade score function never even runs. This prevents junior employees from appearing in senior demand shortlists.

4. COE Score

coe_score = 1.0 if emp.coe == demand.required_coe else 0.5
if demand.required_coe in ("Unknown", ""):
    coe_score = 0.7   # No COE requirement — partial credit
Three states:

COE match (1.0): Employee's practice area matches demand's practice area. Full credit.
COE mismatch (0.5): Different practice area. Half credit. The employee might still have the skills via cross-COE experience.
COE unknown (0.7): The demand has no COE requirement. 70% credit — we cannot distinguish, so we give benefit of the doubt but not full credit.
Why 0.5 for mismatch, not 0.0? Because COE mismatch does not mean inability. A Full Stack developer can contribute to a Data Engineering project. Zero would make cross-COE candidates invisible.

Why 0.7 for unknown, not 1.0? Giving 1.0 for unknown would make COE indistinguishable from the case where every employee's COE matches. The 0.7 creates a slight penalty for data incompleteness, preserving the signal when COE is known.

5. Availability Score

avail_score = max(0.0, min(1.0, emp.remaining_fte / 100.0))
remaining_fte = 100 - total_allocated_fte (computed in SupplyIntelligence)
An employee at 60% allocated has remaining_fte = 40 → avail_score = 0.40
An employee at 0% allocated has remaining_fte = 100 → avail_score = 1.0
An employee at 120% allocated has remaining_fte = -20 → avail_score = max(0, -0.20) = 0.0
The max(0.0) clamps: over-allocation cannot produce a negative availability score.

6. Fragmentation Penalty

excess = max(0, active_projects - FRAGMENTATION_BASE_PROJECTS)  # BASE = 2
penalty = 1.0 - FRAGMENTATION_PENALTY_PER_PROJECT * excess      # 0.10 per extra
return max(FRAGMENTATION_MIN, penalty)                           # FLOOR = 0.50
Business reasoning: An employee on 5 concurrent projects is context-switching constantly. Research on cognitive load shows that beyond 2–3 concurrent streams, each additional stream reduces effectiveness on all streams. A resource manager assigning a 6th project to such an employee is setting them up to underperform everywhere.

Penalty table:

Active Projects	Excess	Penalty	Multiplier
0	0	0.0	1.00
1	0	0.0	1.00
2	0	0.0	1.00
3	1	0.10	0.90
4	2	0.20	0.80
5	3	0.30	0.70
7+	5+	0.50+	floor 0.50
7. Recommendation Confidence

if track == "B":
    return "LOW"  # COE surrogate — always flag for manual review
if composite >= 0.70 and skill_score >= 0.50 and avail_score >= 0.50:
    return "HIGH"
if composite >= 0.45:
    return "MEDIUM"
return "LOW"
This is a multi-condition gate, not a single threshold. HIGH confidence requires ALL three:

Overall composite ≥ 0.70
Skill fit ≥ 0.50 (can actually do the work)
Availability ≥ 0.50 (is reasonably available)
A composite of 0.75 with skill fit of 0.20 would be MEDIUM — the composite is high because COE and grade match perfectly, but the skill fit is weak. A manager should validate manually.

Track B employees are ALWAYS LOW confidence because their skill score is the COE average, not a personal assessment.

8. Full Example — Employee A vs Employee B
Demand: DEMAND_0006, client "Spidy", Consulting COE, Grade 3 minimum, 100% FTE.

Required skills: ["data analytics", "python", "stakeholder management"]

Employee A (EMP917): Consulting COE, Grade 4, 40% remaining FTE, 1 active project, Track A

Skill: Layer 1 matches "python" → score 4.0; Layer 2 matches "data analytics" → 0.68 × 3.5 = 2.38; Layer 3 matches "stakeholder management" → 0.74 × 3.0 × 0.80 = 1.776 → avg = 2.719 → /5.0 = 0.544
COE: "Consulting" == "Consulting" → 1.0
Grade: tier 4, required 3, diff=1 → 0.85
Availability: 40/100 = 0.40
History: 0.5
Fragmentation: 1 project → 1.0 penalty

base = 0.544×0.35 + 1.0×0.25 + 0.85×0.20 + 0.40×0.15 + 0.5×0.05
     = 0.190 + 0.250 + 0.170 + 0.060 + 0.025
     = 0.695
composite = 0.695 × 1.0 × 1.0 = 0.695
Track A, MEDIUM confidence (composite 0.695 ≥ 0.45 but < 0.70).

Employee B (EMP042): Techops COE, Grade 3, 90% remaining FTE, 0 active projects, Track B

Skill (COE average for Techops vs Consulting demand): 0.30 (low because wrong COE skill profile)
COE: "Techops" ≠ "Consulting" → 0.5
Grade: tier 3, required 3, diff=0 → 1.0
Availability: 90/100 = 0.90
History: 0.5
Fragmentation: 0 projects → 1.0 penalty

base = 0.30×0.35 + 0.5×0.25 + 1.0×0.20 + 0.90×0.15 + 0.5×0.05
     = 0.105 + 0.125 + 0.200 + 0.135 + 0.025
     = 0.590
composite = 0.590 × 1.0 × 1.0 = 0.590
Track B, LOW confidence.

Ranking: EMP917 (0.695) > EMP042 (0.590)

EMP917 wins despite lower availability because skill and COE match are far superior. This is the correct business decision: a slightly less available but much better-matched candidate is preferable.

M5 — EXPLAINABILITY ENGINE (RIS Score)
1. Business Purpose
A CTO or COO receives a weekly workforce briefing. They need one number that summarises workforce health. But it cannot be a black box — they need to know what is behind the number so they can act.

The RIS (Resourcing Intelligence Score) is that number. It is a 0–100 score where 100 = perfect workforce health, 0 = critical failure state. More importantly, it decomposes into 4 components so the cause of any deterioration is visible.

2. The RIS Formula

RIS = 100 × (
    0.30 × h_capacity
  + 0.30 × h_demand
  + 0.25 × h_delivery
  + 0.15 × h_pipeline
)
Assertion:


assert abs(sum(RIS_WEIGHTS.values()) - 1.0) < 1e-9
Why these 4 components?

h_capacity — Can we deliver? Are enough people available without burnout?
h_demand — What pressure are we under? How many urgent demands vs available capacity?
h_delivery — Are current projects going well? WSR health signals.
h_pipeline — How good is the data? Can we trust the pipeline?
Why capacity and demand both at 0.30? They are co-equal primary concerns. Supply-demand imbalance is the core problem WDOS exists to solve. Delivery (0.25) is slightly less important because it is lagging — by the time a project goes RED, the staffing decision is already locked. Pipeline (0.15) is a quality signal, not a business outcome.

3. h_capacity Derivation

# Bench rate health: sweet spot is 10-20%, ideal = 15%
if bench_rate < 0.10:
    bench_health = bench_rate / 0.10   # Linear 0→1 from 0 to 10%
elif bench_rate <= 0.25:
    bench_health = 1.0 - abs(bench_rate - 0.15) / 0.15  # Peak at 15%
else:
    bench_health = max(0.0, 1.0 - (bench_rate - 0.25) / 0.25)

over_alloc_penalty = max(0.0, 1.0 - over_alloc_rate * 2.0)
return 0.60 * bench_health + 0.40 * over_alloc_penalty
Bench rate shape (tent function):


bench_health
    1.0    |         ▲
           |        / \
           |       /   \
           |      /     \
    0.0    |_____/       \______
           0   0.10  0.15  0.25  1.0
                bench_rate
Below 10%: too few people on bench, talent risk if someone leaves
At 15%: perfect — healthy buffer without waste
10–25%: acceptable but declining from ideal
Above 25%: too many bench people, cost risk (paying people who aren't billing)
Your data: bench_rate = 159/640 = 0.248 → bench_health = 1 - |0.248 - 0.15|/0.15 = 1 - 0.653 = 0.347

Over-allocation penalty: over_alloc_rate = 123/640 = 0.192 → penalty = max(0, 1 - 0.192 × 2.0) = 0.616

h_capacity = 0.60 × 0.347 + 0.40 × 0.616 = 0.208 + 0.246 = 0.454

4. h_demand Derivation

demand_coverage = min(1.0, bench_fte / max(1, confirmed_fte))
urgency_penalty = max(0.0, 1.0 - (overdue / max(1, total_demands)))
return 0.50 * demand_coverage + 0.50 * urgency_penalty
demand_coverage: Can the bench cover confirmed demand FTE?

bench_fte = 159 × 100 = 15,900 FTE units
confirmed_fte = 13 × 100 = 1,300 FTE units (13 confirmed demands at 100% FTE each)
demand_coverage = min(1.0, 15900/1300) = min(1.0, 12.23) = 1.0
urgency_penalty: How many demands are overdue?

overdue = 74
total = 293
urgency_penalty = max(0, 1 - 74/293) = max(0, 0.747) = 0.747
h_demand = 0.50 × 1.0 + 0.50 × 0.747 = 0.874

5. h_delivery Derivation

for col in status_cols:   # scope, schedule, quality, csat, team
    green = (active == "GREEN").sum()
    amber = (active == "AMBER").sum()
    col_score = (green × 1.0 + amber × 0.5) / len(active)
    scores.append(col_score)
return mean(scores)
The 3-state WSR formula:

GREEN row = 1.0
AMBER row = 0.5
RED row = 0.0
This is weighted averaging of status across 71,205 WSR rows. Each of the 5 dimensions (scope, schedule, quality, CSAT, team) contributes equally to h_delivery.

Why equal weights? All 5 dimensions represent delivery health equally. Schedule delays matter as much as quality issues.

Your data: ~65% GREEN, ~30% AMBER, ~5% RED across dimensions → h_delivery ≈ 0.65 × 1.0 + 0.30 × 0.5 = 0.65 + 0.15 = 0.80

6. h_pipeline Derivation

return 0.35 × high_conf + 0.35 × pipeline_quality + 0.30 × diversity
high_conf = fraction of pipeline with HIGH or MEDIUM data confidence
pipeline_quality = confirmed_ratio + 0.5 × high_ratio (mix quality)
diversity = min(1.0, unique_COEs / 7.0)
This captures: Is the pipeline data trustworthy? Is it skewed toward uncertain deals? Is it diversified across practice areas?

7. Final RIS Calculation

RIS = 100 × (0.30 × 0.454 + 0.30 × 0.874 + 0.25 × 0.800 + 0.15 × 0.35)
    = 100 × (0.136 + 0.262 + 0.200 + 0.053)
    = 100 × 0.651
    = 65.1 ≈ 64.8 (with rounding in sub-calculations)
Label thresholds:

≥ 90: EXCELLENT
≥ 75: HEALTHY
≥ 60: MODERATE RISK ← your score of 64.8 falls here
≥ 45: HIGH RISK
< 45: CRITICAL
8. Cost of Indecision

weekly_revenue_at_risk = (total_fte_undecided / 100.0) × WORKING_DAYS_PER_WEEK × DAILY_BILLING_RATE_GBP
13 confirmed demands, all undecided
total_fte_undecided = 13 × 100 = 1300 FTE%
weekly_revenue_at_risk = (1300/100) × 5 × 600 = 13 × 5 × 600 = £39,000/week
Every week JMAN delays staffing confirmed demands = £39,000 in unbilled revenue. This number appears in the Decision Hub header.

M6 — ALLOCATION REPORT (Supply Intelligence)
1. Utilisation Band Classification
Every delivery employee is classified into one of 4 bands:


remaining_fte = 100 - total_allocated_fte (non-BAU, current allocations only)

OVER    : remaining_fte < 0      (more than 100% allocated)
FULL    : 0 ≤ remaining_fte ≤ 10 (90–100% allocated)
PARTIAL : 10 < remaining_fte < 100 (10–90% allocated — has spare capacity)
BENCH   : remaining_fte == 100    AND active_project_count == 0
Why is BENCH not just remaining_fte == 100? An employee could have 100% remaining FTE if all their current projects are BAU. Bench means specifically zero non-BAU project allocations. The BAU filter is critical here.

Real numbers:

OVER: 123 employees (19.2% of delivery team)
BENCH: 159 employees (24.8%)
PARTIAL + FULL: the remainder
2. Shadow Resources
An employee can log timesheet hours against a project without having a formal allocation record. This is a shadow resource — they are contributing but not tracked.


# Timesheet entries on projects where no formal allocation exists
shadow = timesheet_employees - allocated_employees   # set difference
Shadow resources represent informal contribution that is invisible to capacity planning. If a Manager is shadowing a junior consultant's work on a project with no allocation, the project appears to be run entirely by a junior when it is actually being supervised by a senior.

3. Remaining FTE Calculation

total_allocated_fte = SUM(allocation_by_percentage) 
    WHERE is_current = True 
    AND is_bau = False
    GROUP BY employee_id

remaining_fte = 100.0 - total_allocated_fte
Example: EMP_042 has allocations to:

PROJECT_A: 60% (current, non-BAU)
PROJECT_B: 30% (current, non-BAU)
TRAINING_BAU: 10% (current, BAU — excluded)
total_allocated_fte = 60 + 30 = 90%
remaining_fte = 100 - 90 = 10% → FULL band

If the employee were allocated 110% total non-BAU: remaining_fte = -10 → OVER band.

M7 — PROJECT HEALTH
1. Business Purpose
A project going RED in Week 6 of a 12-week engagement is a delivery failure signal. If the resource manager knew in Week 3 that schedule was AMBER, they could intervene. Project Health turns 71,205 WSR rows into a per-project RAG signal.

2. The 5-Dimension RAG Logic
Each WSR row contains 5 status columns:

scope_status — is scope being managed correctly?
schedule_status — is the project on time?
quality_status — are quality gates being met?
csat_status — is the client satisfied?
team_status — is the team functioning well?
Each is one of: GREEN, AMBER, RED, NO_COLOR

Project health rule:

If ANY dimension is RED in ANY week → project is at-risk
Worst RAG across all dimensions and recent weeks = overall project health
RED projects in your data: ~5 currently active non-BAU projects with at least one RED dimension in the recent reporting window. These are the projects shown in the RED section of the Project Health dashboard.

3. Why "Recent Window" Matters
The WSR week_start_date column is corrupt (Excel MM:SS artefact). So "recent" cannot be defined chronologically. Instead, Project Health uses the last N report entries per project, treating them as the most recent signal regardless of date.

This is a pragmatic engineering choice: imperfect temporal signal is better than no temporal signal. The limitation is disclosed.

M8 — FORECAST ENGINE
1. Business Purpose
Hiring takes 2–3 months. If you discover in October that you need 20 Data Engineers in November, it is too late. The Forecast Engine answers: "Will we have enough people in 3 months and 6 months, by practice area?"

Why not use LSTM or Prophet?

LSTM (Long Short-Term Memory, a deep learning model) requires thousands of data points of historical time series to train. You have 293 pipeline demands and 12–18 months of history. LSTM would overfit catastrophically. You would be fitting a neural network to 293 rows.
Prophet (Facebook's forecasting library) is designed for time-series with strong seasonality (daily, weekly, yearly patterns). Consulting firm pipeline does not have calendar seasonality. Prophet would add complexity with no benefit.
What we chose: Probability-weighted statistical aggregation. Simple, interpretable, correct for the data volume, and produces auditable results that a manager can challenge.
2. P25/P50/P75 Scenarios — Derivation from First Principles
Business context: Pipeline conversion is uncertain. Some demands will close, others will not. Rather than pick one number, we produce three scenarios:

P25 (Conservative): Only high-probability demands convert. Hiring minimum.
P50 (Base case): Expected conversion. Standard planning assumption.
P75 (Optimistic): Higher conversion than expected. Hiring maximum.
The mathematical derivation:


for d in relevant:   # demands starting within horizon
    fte = d.fte_required
    prob = d.probability

    # P25: conservative — only high-prob demands
    if prob >= 0.65:
        result[coe]["p25"] += fte * prob

    # P50: all demands weighted by probability
    result[coe]["p50"] += fte * prob

    # P75: optimistic — all demands at face value
    result[coe]["p75"] += fte
P50 is Expected Value: Demand_P50 = SUM(FTE_i × P_i) over all relevant demands.

This is the expected value formula from probability theory: E[X] = Σ(x_i × P(x_i)).

P75 is total face value: Assumes all pipeline converts. Upper bound.

P25 filters on probability ≥ 0.65: Includes only demands at "Propose & Negotiate" stage or better, still weighted by their probability. This is a conservative lower bound.

Why P25/P50/P75 and not confidence intervals? A formal confidence interval requires a probability distribution over outcomes, which requires historical calibration. We do not have enough data. The three scenarios are disclosure of planning uncertainty rather than statistical confidence intervals.

3. Supply Calculation

for coe, group in delivery_cap.groupby("coe"):
    avail = group.loc[group["remaining_fte"] > 0, "remaining_fte"].sum()
    result[str(coe)] = round(avail, 1)
Supply = total spare FTE across all delivery employees with positive remaining FTE, by COE. This is a snapshot of available capacity today, used as the supply baseline for both 3-month and 6-month horizons.

Limitation: This does not model employee release dates. A proper 3-month supply model would sum (remaining_fte × weeks_available_in_horizon) for each employee. The current model is a point-in-time snapshot, not a horizon-integrated forecast. This is disclosed in the Limitations section.

4. Gap Calculation and Risk Classification

gap_p50 = supply_fte - dem_row["p50"]
if gap_p50 < -50:
    risk = "SHORTAGE"
elif gap_p50 > 100:
    risk = "SURPLUS"
else:
    risk = "BALANCED"
Thresholds:

SHORTAGE threshold: -50 FTE (roughly half a person's capacity). Below this = concrete hiring needed.
SURPLUS threshold: +100 FTE (a full person). Above this = potential overheating / consider redeployment.
BALANCED: gap is within ±50 FTE.
Full example:

Data Engineering at 3-month horizon:

Supply FTE: 2,800 (sum of remaining_fte for all Data Engineering employees)
Demand P50: 4,200 (all Data Engineering demands × probability)
Gap P50: 2,800 - 4,200 = -1,400 → SHORTAGE
This means JMAN needs approximately 14 more full-time Data Engineers (1400 FTE / 100 per person) over the next 3 months to meet expected demand.

M9 — SIMULATION ENGINE
1. Business Purpose
A resource manager is about to assign EMP917 to DEMAND_0006. Before confirming, they want to know: if I take EMP917 off the bench, what happens to all other open demands? Will any other demand lose its top candidate? Will EMP917 still have capacity?

The Simulation Engine answers this "what-if" question in real time without committing the decision.

2. How Simulation Works

Input: employee_id="EMP917", demand_id="DEMAND_0006"

1. Note EMP917's current remaining_fte (e.g. 40%)
2. Subtract DEMAND_0006's FTE requirement (100%) from EMP917's available FTE
   → EMP917's new remaining_fte = 40 - 100 = -60% (over-allocated)
3. Re-score all other open demands using updated capacity
4. Identify demands where EMP917 was the top candidate and is no longer available
5. Identify demands where EMP917 was the only viable candidate
6. Return: impact summary, conflict list, downstream risk
Single-Point-of-Exposure (SPE): If EMP917 is the only assessed person for a required skill area, and you assign them to DEMAND_0006, that skill is now at zero coverage. The simulation flags this.

M10 — STRATEGIC ADVISOR (AI Architecture)
1. The Responsible AI Boundary — ADR-009
This is the most important architectural decision in WDOS. Read it carefully because judges and architects will probe this.

The rule:


Deterministic Engine → scores, ranks, calculates → TRUTH
LLM (AI Copilot)    → narrates, explains         → PROSE ONLY
The LLM never produces a number. The LLM never changes a ranking. The LLM never makes a recommendation. Every figure the LLM mentions — every score, every £ amount, every count — was computed by the deterministic engine and passed to the LLM as structured input.

Why is this Responsible AI?

LLMs hallucinate. They produce confident-sounding numbers that are wrong. If the LLM ranked candidates, it might say "EMP042 has a 0.85 skill score" when the real score is 0.34. A resource manager trusting that number would make a bad hire.

By separating computation from narration:

Every displayed number is traceable to a specific formula and data source
The LLM can be swapped, upgraded, or removed without changing any output
When the LLM is unavailable, the system falls back to deterministic summaries — the business decision still works
ADR = Architecture Decision Record. A formal document recording why an architectural decision was made, what alternatives were considered, and what trade-offs were accepted. docs/ADR/ADR-009-strategic-advisor.md is the permanent record of this decision.

2. The LLM Engine Architecture
Provider chain:


1. OpenRouter (7 free models, tried in order)
   ↓ if all fail
2. Groq (4 free models, tried in order)
   ↓ if all fail
RuntimeError

OPENROUTER_MODELS = [
    "openai/gpt-oss-120b:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "google/gemma-4-31b-it:free",
    ...
]
GROQ_MODELS = [
    "llama-3.3-70b-versatile",
    "gemma2-9b-it",
    ...
]
Why sequential fallback instead of parallel? Cost and latency. If the first model answers in 2 seconds, you do not need to call 10 models. Parallel calls would waste API quota and increase cost. Sequential fallback with 429 handling (rate limit retry) gives maximum resilience at minimum cost.

The in-process cache:


_RESPONSE_CACHE: dict[str, str] = {}

def _cached_call(cache_key, system, user, ...):
    if cache_key in _RESPONSE_CACHE:
        return _RESPONSE_CACHE[cache_key]
    result = _call(...)
    _RESPONSE_CACHE[cache_key] = result
    return result
Why? Streamlit re-runs the entire Python script on every user interaction. Without caching, asking "Why is EMP917 recommended?" would call the LLM API every time the user scrolls the page. Cache key is a SHA-256 hash of the inputs, so the same question with the same data always returns the cached response.

3. The 5 LLM Functions
Function	Input	Output	Where used
explain_recommendation	Employee+demand evidence	3-part: Headline|Detail|Confidence	Decision Hub "AI Explain" button
generate_briefing	RIS snapshot	Executive bullet-point briefing	Executive Dashboard
compare_candidates	Two candidates' deterministic scores	Trade-off narration	Decision Hub comparison mode
narrate_portfolio	Portfolio facts dict	Strategic narrative	Executive Dashboard
answer_question	NL question + context dict	Bullet-point answer	AI Copilot page
Every function: system prompt instructs simple English + bullet points + quote actual numbers. User prompt provides the pre-computed numbers. The LLM's job is only to make the numbers readable.

M11 — UI (DASHBOARD LAYER)
1. System Architecture

ui/app.py                    ← Streamlit entry point, session state, WDOSApp boot
ui/pages/
  1_Decision_Hub.py          ← Problem 1a: who to assign to each demand
  2_Executive_Dashboard.py   ← RIS, 5 Q&A cards, executive briefing
  3_Project_Health.py        ← Problem 2: delivery health, RED/AMBER projects
  4_Allocation_Report.py     ← Problem 3: per-employee utilisation
  5_Capacity_Check.py        ← Can we take this on?
  6_AI_Copilot.py            ← Natural language workforce Q&A
  7_Employee_360.py          ← Single-employee intelligence profile
2. The Session State Pattern

# In ui/app.py:
if "app" not in st.session_state:
    app = WDOSApp()
    app.boot()
    st.session_state["app"] = app
app = st.session_state["app"]
st.session_state persists across Streamlit page navigations and re-runs. Without this, every page visit would re-boot the WDOSApp (14 seconds re-load each time). With this, boot happens once per browser session and all 7 pages share the same instantiated, loaded engine.

3. Page-by-Page: Where Every Value Comes From
Page 1 — Decision Hub:

UI Element	Source	Module
Demand list	app.action_queue()	DemandIntelligence
"X demands need attention"	len(confirmed)	DemandIntelligence
"£X/week at risk"	cost_of_indecision()["weekly_revenue_at_risk_gbp"]	ExplainabilityEngine
Ranked candidates	app.recommend(demand_id, top_k=10)	DecisionEngine
Composite score bar	rec.composite_score	DecisionEngine
Track A/B badge	rec.track	SkillIntelligence
Evidence breakdown	rec.evidence (list of EvidenceItem)	DecisionEngine
"AI Explain" text	app.explain_recommendation(rec, demand_id)	LLMEngine
Simulation impact	app.simulate(emp_id, demand_id)	DecisionSimulator
Page 2 — Executive Dashboard:

UI Element	Source
RIS Score banner (64.8)	app.ris().ris_score
h_capacity, h_demand bars	app.ris().h_capacity × 100 etc.
5 Q&A Cards	Hardcoded questions → app.chat(question)
"Generate Briefing"	app.generate_briefing()
Data Fingerprint table	app.data_fingerprint()
"X CRITICAL / Y HIGH issues"	Count from app.data_fingerprint()["overall_critical"]
Page 5 — Capacity Check:

The user selects demands from a multi-select widget. The engine computes:


result = app.capacity_check(selected_demand_ids)
# result contains:
# total_required_fte, total_available_fte, total_gap_fte
# by_coe: list of COE-level breakdown
The verdict ("YES — you can take this on" / "NO — you are X FTE short") is purely mathematical, no AI involved.

M12 — APIs
1. FastAPI Layer
The FastAPI routes in api/routes.py expose the same WDOSApp methods as HTTP endpoints, enabling external systems (BI tools, HubSpot webhooks, Power BI) to consume WDOS outputs.

Key endpoints:

Method	Path	What it does
GET	/health	System health, boot status
GET	/ris	Current RIS score and components
GET	/demands	Full action queue
GET	/recommend/{demand_id}	Top-K candidates for a demand
POST	/simulate	What-if simulation
GET	/forecast	3m and 6m supply-demand gap
GET	/employees/{emp_id}/360	Full employee profile
Request validation: FastAPI uses Pydantic models for request/response schemas. If a request contains an invalid demand_id, the API returns 422 Unprocessable Entity with field-level validation errors.

Why REST over GraphQL? REST is sufficient for this use case — each endpoint has a clear, bounded response. GraphQL would add complexity (schema definition, resolver logic) with no benefit for the relatively fixed query patterns of a dashboard.

M13 — REPOSITORY STRUCTURE

Hackathon/
├── application/
│   └── orchestrator.py          ← WDOSApp: single entry point for all use cases
├── api/
│   └── routes.py                ← FastAPI REST endpoints
├── config/
│   ├── settings.py              ← All constants, weights, file paths, financial model
│   └── logging_config.py
├── core/
│   ├── ports.py                 ← Domain contracts (Protocols + dataclasses)
│   ├── trust/                   ← M1: data loading and validation
│   │   ├── trust_engine.py
│   │   ├── loaders.py
│   │   └── validators.py
│   ├── supply/                  ← M6: workforce supply state
│   ├── demand/                  ← M3: pipeline demand catalog
│   ├── skill/                   ← M2: 3-layer skill matching
│   ├── decision/                ← M4: multi-criteria scoring
│   ├── explainability/          ← M5: RIS score + cost of indecision
│   ├── forecasting/             ← M8: P25/P50/P75 gap forecast
│   ├── simulation/              ← M9: what-if simulation
│   ├── risk/                    ← Risk Intelligence: burnout, SPE, resignation
│   ├── project_health/          ← M7: WSR-based delivery health
│   ├── allocation/              ← M6: utilisation banding + shadow resources
│   ├── llm/                     ← M10: AI Copilot + Responsible AI boundary
│   ├── memory/                  ← Decision Memory: SQLite audit log
│   ├── strategy/                ← Portfolio Analytics: deterministic business intelligence
│   └── employee360/             ← 360° employee profile assembly
├── ui/
│   ├── app.py                   ← Streamlit entry point
│   └── pages/                   ← 7 dashboard pages
├── tests/                       ← 26 tests, all passing
├── data/
│   ├── source/                  ← Raw data files (git-tracked)
│   └── validated/               ← Parquet cache + quality reports (git-ignored)
└── docs/ADR/                    ← Architecture Decision Records
Why hexagonal (ports-and-adapters) architecture?

core/ports.py defines 4 Protocol contracts:


class IDataStore(Protocol):
    def get(self, name: str) -> pd.DataFrame: ...

class ISupplyIntelligence(Protocol):
    def get_snapshot(...) -> SupplySnapshot: ...

class IDemandIntelligence(Protocol):
    def get_catalog() -> list[DemandRecord]: ...

class IDecisionEngine(Protocol):
    def recommend(...) -> list[DecisionRecommendation]: ...
No module in core/ imports another module's implementation. They only import from core/ports.py. This means:

You can swap TrustEngine for a database-backed implementation without touching DecisionEngine
You can test DecisionEngine with a mock DataStore
Each module is independently testable
This is enterprise architecture applied correctly: the business logic (ports) is separated from the infrastructure (adapters).

COMPLETE END-TO-END SYSTEM FLOW
A new HubSpot opportunity arrives. Here is what happens, step by step:


1. HubSpot opportunity created
   → Exported to pipeline_details.xlsx (or via API in production)

2. WDOS boots (or receives a force_reload event)
   ↓
3. TRUST ENGINE
   - Loads pipeline.xlsx via load_pipeline()
   - Validates: checks deal_stage, probability field, FTE format
   - Issues DatasetReport: data_confidence = "LOW" if fields missing
   - Writes pipeline.parquet
   ↓
4. DEMAND INTELLIGENCE
   - Reads pipeline.parquet via engine.get("pipeline")
   - Parses each row into DemandRecord
   - Assigns confidence_tier: "CONFIRMED" / "HIGH" / "PROBABILISTIC"
   - Assigns probability prior from DEMAND_PROBABILITY_PRIOR dict
   - Sets is_overdue if start_date < today
   - Builds action queue sorted by (tier, overdue, probability)
   ↓
5. EXPLAINABILITY ENGINE
   - Computes h_demand: new demand increases demand_coverage and urgency_penalty
   - RIS score recalculated: may drop if confirmed demand now unmet
   - cost_of_indecision: £/week at risk increases
   - Executive Dashboard refreshes automatically
   ↓
6. DECISION ENGINE (triggered when resource manager opens Decision Hub)
   - Resource manager selects the new demand from action queue
   - Engine calls recommend(demand_id, top_k=10)
   - For each employee:
       a. Grade hard-block check
       b. SkillIntelligence.match_employee_to_demand() → skill_score, track
       c. COE match score
       d. Grade proximity score
       e. Availability score from SupplyIntelligence
       f. History score (0.5 placeholder)
       g. Fragmentation penalty
       h. Composite = weighted sum × penalties
   - Sort descending, return top 10
   ↓
7. RECOMMENDATION DISPLAYED
   - Decision Hub shows ranked candidates with evidence chain
   - Each EvidenceItem shows: factor, raw_score, weight, weighted_score, explanation
   - Manager clicks "AI Explain" on top candidate
   ↓
8. LLM ENGINE (Responsible AI boundary enforced)
   - explain_recommendation() called with deterministic evidence
   - System prompt: "do not invent numbers, only narrate given evidence"
   - User prompt: structured dict of scores and context
   - LLM returns: "Headline | Detail | Confidence_Note"
   - LLM response displayed alongside deterministic scores
   ↓
9. SIMULATION (optional — manager clicks "Simulate")
   - DecisionSimulator temporarily subtracts FTE from employee
   - Re-scores all other open demands
   - Returns: conflicts, capacity impact, SPE risk
   - Manager reviews impact before deciding
   ↓
10. MANAGER APPROVES / OVERRIDES
    - app.record_decision(demand_id, employee_id, action="APPROVED") or "OVERRIDDEN"
    - DecisionMemory writes to SQLite: decision, reason, override_reason if applicable
    - Acceptance rate updated per COE
    ↓
11. FORECAST UPDATE
    - New demand now counted in 3m/6m horizon
    - If demand adds to a COE where gap_p50 < -50, SHORTAGE flag activates
    - Hiring recommendation surfaced in 6-Month Forecast sheet
    ↓
12. EXECUTIVE DASHBOARD UPDATE
    - RIS recalculates with new demand state
    - cost_of_indecision updates if new confirmed demand is undecided
    - Briefing regenerated next time manager clicks "Generate Briefing"
50 INTERVIEW QUESTIONS
I will ask. You answer. If you are unsure, say so — I will correct and teach.
Q1: A judge asks: "Why does WDOS use a weighted sum for the composite score rather than a neural network?" What do you say?

Model Answer: We have no labelled training data. There are no historical examples of "this employee was assigned to this demand and it was a good outcome." Without training data, a neural network would not generalise — it would overfit to random noise. The weighted sum is designed by domain experts, produces interpretable results, and every factor can be individually examined and challenged. In a decision-support context, interpretability is more important than marginal accuracy gain from a black-box model.

Q2: "What is the difference between Track A and Track B? Why does Track B never return zero?"

Model Answer: Track A employees have personal skill assessment data in the S-matrix (286 employees). Their score is computed from actual proficiency scores. Track B employees have no skill data (756 employees). Rather than scoring them zero — which would make them invisible to the recommender — they receive the COE population average vector. This ensures every employee has a meaningful, non-zero skill signal. COE averages are always positive because they are computed from assessed employees in that practice area. Track B employees are flagged as LOW confidence so resource managers know to validate manually.

Q3: "Explain cosine similarity from first principles. Why not use Euclidean distance?"

Model Answer: Cosine similarity measures the angle between two vectors: cos(θ) = (A·B) / (||A|| × ||B||). It normalises by vector magnitude, so it measures direction rather than length. Euclidean distance ||A - B|| is magnitude-sensitive — a short vector can appear close to the origin but far from a long vector pointing the same direction. In skill matching, a sub-skill name "Python" has 6 characters vs "Machine Learning" with 16. Euclidean would penalise longer strings just for having more character n-grams. Cosine ignores length and measures only the overlap pattern of character n-grams, which is what we actually care about.

Q4: "The RIS score is 64.8. What does that mean, and what is the single biggest driver pulling it down?"

Model Answer: 64.8 falls in the MODERATE RISK band (60–75). The system has no critical failures but has concrete risk factors. The single biggest driver pulling the score down is h_capacity at approximately 0.45, weighted at 30% of RIS. The bench rate of 24.8% is above the optimal 25% ceiling, and 123 employees are over-allocated (19.2%), generating a significant over-allocation penalty. The demand component h_demand is actually healthy at 0.87 — bench easily covers confirmed FTE demand. But delivery risk and pipeline data gaps keep the overall score in the moderate range.

Q5: "If a resource manager overrides your top recommendation and picks rank 3, what happens?"

Model Answer: The override is recorded in the Decision Memory SQLite database with the reason (Business Exception). The system does not prevent the override — a human always makes the final call. The override feeds the acceptance_rate metric per COE. If overrides cluster on a particular COE or demand type, the override_breakdown() report surfaces this to leadership. Future training data, if collected over 12+ months, could be used to recalibrate the scoring weights using the acceptance rate as a proxy for recommendation quality.

Q6: "Why is BAU filtering the most important business rule in the Trust Engine?"

Model Answer: BAU allocations are admin overhead — meetings, internal projects, bench time. Every employee has some BAU allocation by definition. If BAU is included in utilisation calculations, every person appears 40–100% utilised even when they have zero client project work. The bench appears empty. Confirmed demand appears impossible to cover. Every downstream calculation — utilisation bands, capacity check, recommendation availability score — would be wrong. BAU filtering is the foundation on which all workforce intelligence rests.

Q7: "The composite score formula has weights. Who decided the weights? How would you validate them?"

Model Answer: The weights (skill=0.35, coe=0.25, grade=0.20, avail=0.15, history=0.05) are business priors set by domain experts. They have not been statistically validated because there is no labelled outcome data. Validation would require: (1) logging which recommendations are accepted vs overridden over 6–12 months, (2) tracking delivery outcomes for accepted recommendations (project success rate), (3) running a regression or Bayesian update to calibrate weights against outcomes. The current weights are defensible from first principles but should be treated as initial estimates to be refined with data.

Q8: "What is hexagonal architecture and why did you use it?"

Model Answer: Hexagonal (ports-and-adapters) architecture separates business logic from infrastructure through interfaces called Ports. In WDOS, core/ports.py defines 4 Protocol interfaces: IDataStore, ISupplyIntelligence, IDemandIntelligence, IDecisionEngine. No core module depends on another module's concrete implementation. The benefits: (1) each module is independently unit-testable with a mock, (2) any layer can be swapped without touching others — swap TrustEngine for a PostgreSQL adapter and DecisionEngine requires no changes, (3) the codebase scales cleanly as new modules are added.

Q9: "Why does the Demand Intelligence module have 3 tiers instead of just 2 (confirmed vs unconfirmed)?"

Model Answer: The business reality has 3 distinct states. CONFIRMED = legal obligation, must be actioned immediately. HIGH = strong commercial intent, likely but not guaranteed, should be planned for with moderate urgency. PROBABILISTIC = early-stage pipeline, useful for long-horizon hiring planning but not for immediate resource allocation. Two tiers (confirmed/not) would create a false binary: a "Deal Won" demand that converts 80% of the time has very different planning implications from a "Scoping Approval" at 50%. The 3-tier model maps to how a real resource manager thinks about pipeline.

Q10: "What is the cost of indecision and how is it calculated?"

Model Answer: Cost of indecision = revenue JMAN is not earning because confirmed demands have no assigned employee. Formula: (total_unassigned_fte / 100) × 5 days × £600/day. With 13 confirmed demands at 100% FTE each: (1300/100) × 5 × 600 = £39,000/week. This number is a transparent assumption — the £600/day blended rate is a configurable placeholder, not derived from actual rate cards (which were not in the source data). It is disclosed in the README sheet of the Excel and in the UI. A firm can set WDOS_DAILY_BILLING_RATE=850 as an environment variable to adjust it.

Q11: "What does P25/P50/P75 represent in the Forecast Engine? Are they percentiles?"

Model Answer: They are scenarios, not statistical percentiles. P50 is the expected value scenario (all demands weighted by probability). P25 is the conservative scenario (only high-confidence demands, still weighted). P75 is the optimistic scenario (all demands at face value, unweighted). The naming convention is borrowed from percentile language to convey "conservative / base / optimistic" in a familiar notation, but they are not computed from a distribution function. A proper quantile-based forecast would require a full probability distribution over pipeline conversion, which we do not have. Judges may challenge this naming — the honest answer is "they are planning scenarios, not statistical quantiles."

Q12: "Why does h_demand score higher when confirmed demands are LOWER?"

Model Answer: h_demand measures pressure on the workforce. High confirmed demand relative to bench capacity means high pressure — the system is being asked to deliver more than it currently can. A high h_demand score means LOW pressure — bench easily covers confirmed demand. This counter-intuitive directionality is common in health scores: high h = healthy, low h = stressed. The component is named h_demand (demand health), not demand pressure. With 13 confirmed demands and 159 bench employees, demand_coverage = 15,900 / 1,300 = 12.2 → capped at 1.0. Demand pressure is low, so h_demand is high (0.87).

Q13: "What is a sentinel date and why do you need to detect them?"

Model Answer: Sentinel dates are placeholder end dates for open-ended Managed Services contracts where the actual end date is unknown: 2030-12-31, 2030-09-30, 2035-12-31. They mean "this contract is ongoing indefinitely." If used in "when does this person free up?" calculations, employees on Managed Services appear locked until 2030. The system would think these employees have zero available capacity for new projects. Detection replaces sentinel dates with None, so these allocations are treated as ongoing rather than ending in 2030.

Q14: "An Architect asks: what would change if JMAN switched from HubSpot to Salesforce for pipeline management?"

Model Answer: Only one file changes: core/trust/loaders.py, specifically the load_pipeline() function. Because the Trust Engine is the only module that reads raw files, and because all downstream modules consume engine.get("pipeline") as a validated DataFrame with standardised columns (demand_id, client, deal_stage, fte_required, etc.), the downstream modules see no difference. The loader translates Salesforce field names to the canonical schema expected by DemandIntelligence. This is the adapter in the hexagonal architecture — the business logic (DemandIntelligence) is insulated from the infrastructure (which CRM system).

Q15: "What is the fragmentation penalty? What is the business justification?"

Model Answer: The fragmentation penalty reduces the composite score of employees on too many concurrent projects. Beyond 2 active projects, each additional project costs 10% of the score, floored at 50%. Justification: cognitive science research on attention and productivity shows that context-switching between more than 2–3 concurrent streams materially reduces throughput on each stream. More practically: an employee on 5 projects can give each project approximately 20% of their attention and coordination overhead. A resource manager adding them to a 6th project is setting that project up for underdelivery.

Q16: "Why is the at-risk penalty currently a no-op?"

Model Answer: The AT_RISK_PENALTY (0.85) is designed to penalise employees already working on RED-rated projects, since pulling their attention further would worsen those at-risk projects. However, empirical measurement on this dataset showed that employees on RED projects are already fully allocated, so they never appear in the top-10 recommendations for new demands regardless — the availability score naturally excludes them. Applying the 0.85 penalty on top of already-low availability scores changes zero rankings across all 13 confirmed demands and all 40 action-queue demands. We kept the infrastructure in place (correct at-risk project set is still computed from WSR) so a future dataset where RED-project employees retain spare capacity can activate the penalty without code changes.

Q17: "How does the grade hard-block work? Give an example."

Model Answer: Before computing any scores, the engine checks: if emp.grade_tier < demand.required_grade_min: return None. If an employee is below the minimum grade, they are excluded from results entirely — no composite score is computed, they never appear in the shortlist. Example: DEMAND requires minimum Grade 4 (Senior Consultant). An employee at Grade 2 (Associate Consultant) is excluded. The rationale is that a business decision to assign a Grade 2 to a Grade 4 role is a governance violation — JMAN has contracted to deliver the work at a certain seniority level. The system enforces this as a hard gate, not a soft penalty.

Q18: "What is a DatasetReport? What happens if a dataset has a CRITICAL issue?"

Model Answer: DatasetReport is a dataclass in core/ports.py that captures: dataset name, validated_at timestamp, raw_rows, valid_rows, and a list of ValidationIssue objects. Each ValidationIssue has a severity (CRITICAL/HIGH/MEDIUM/LOW/INFO), a check name, description, count, percentage, and sample values. If a dataset has CRITICAL issues, the TrustEngine logs logger.error("FATAL: ...") and raises the exception — boot halts. The BootStatus object has ok = (critical_issues == 0). In practice, the one CRITICAL (duplicate project IDs) is handled by deduplication in the loader before validation, so validation itself does not raise CRITICAL errors.

Q19: "A CTO asks why the system uses OpenRouter with Groq fallback instead of a single cloud AI provider."

Model Answer: Free-tier rate limits are aggressive. OpenRouter provides access to 7 different free models from GPT-4 level down to Gemma. When one model hits its rate limit, the system tries the next. Groq provides a second completely independent provider with 4 additional free models. The fallback chain gives us 11 models across 2 providers before the system raises an error. In a hackathon setting, this is essential — you do not control when rate limits reset. In production, this would be replaced with a paid API key to a single provider with SLA guarantees.

Q20: "Explain the difference between data_confidence and recommendation_confidence."

Model Answer: data_confidence is a property of the DEMAND — it measures how complete and reliable the pipeline record is. A demand with missing skillset, no start date, and no COE has LOW data_confidence regardless of how good the recommendations are. recommendation_confidence is a property of the EMPLOYEE-DEMAND PAIRING — it measures how confident we are in this specific recommendation. It is HIGH only when composite ≥ 0.70, skill ≥ 0.50, and availability ≥ 0.50, AND the employee is Track A. The two axes are independent: you can have HIGH data confidence in a demand but LOW recommendation confidence for a specific employee.

Q21: "What is the S-matrix? What are its dimensions? Why is it sparse?"

Q22: "MiniLM produces a 384-dimensional vector. What does each dimension represent?"

Q23: "Why is the TF-IDF vectoriser using char_wb analyser instead of word tokens?"

Q24: "How does the COE capacity breakdown change after the 3-layer COE inference fix? What was wrong before?"

Q25: "What is Single-Point-of-Exposure and why is it a risk flag?"

Q26: "An employee has remaining_fte = -30. What does this mean? How did it happen? What is the system response?"

Q27: "The Forecast Engine uses demand start dates. What happens to demands with no start date?"

Q28: "Why does the Trust Engine write parquet files? Why not keep everything in memory?"

Q29: "How does the Decision Hub display evidence? What is an EvidenceItem?"

Q30: "What is the business meaning of a bench rate of 20%? Is 20% healthy or unhealthy?"

Q31: "Why does the system use Streamlit instead of a React frontend?"

Q32: "How would you add a new scoring factor (say, 'language match') to the composite score?"

Q33: "What is the WDOSApp orchestrator? Why does everything go through it?"

Q34: "What is the Decision Memory module? What does it store? How would it improve the history score over time?"

Q35: "How does the NL query parser work? What does it produce?"

Q36: "What does cached_property do in Python? Why is it used in SkillIntelligence?"

Q37: "Why are the scoring weights an assertion rather than just a comment?"

Q38: "What is the Employee 360 page? What data sources does it assemble?"

Q39: "Explain the RIS label thresholds. Why is 64.8 MODERATE RISK and not HIGH RISK?"

Q40: "How would WDOS be different if JMAN had historical outcome data (whether recommendations worked well)?"

Q41: "What is the difference between get() and get_validated() on TrustEngine?"

Q42: "A demand has required_coe = 'Unknown'. How does the Decision Engine handle it?"

Q43: "What is the Portfolio Analytics module? How is it different from the Explainability Engine?"

Q44: "Explain the boot sequence from WDOSApp.boot(). In what order are the 8 components initialised and why?"

Q45: "Why is the benchmark rate penalised both above 25% AND below 10%?"

Q46: "What is the Responsible AI boundary in plain English? Give me an example of what the LLM is NOT allowed to do."

Q47: "How many tests pass? What do they test? What important things are NOT tested?"

Q48: "The pipeline data has no required_coe field that maps cleanly. How did you handle this?"

Q49: "If the LLM API is down, does the system still work? What degrades?"

Q50: "A resource manager says 'I trust the composite score but not the LLM explanation.' Is that a valid concern?"