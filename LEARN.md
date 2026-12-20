# LEARN.md: is project ko poora samjho

Interview mein har line tumse poochhi ja sakti hai. Is order mein padho, har file kholke, aur har section ke end wale sawaal ka jawab khud bolke dekho.

## 1. Flow (30 second mein)

USGS API se data aata hai, phir `ingest.py` use saaf karta hai aur monthly Parquet files mein daalta hai. DuckDB un files ko table ki tarah query karta hai. `analytics.py` aur `sql/` analysis karte hain, aur `app.py` dashboard dikhata hai. Roz ye sab ek GitHub Action apne aap chalata hai.

## 2. `ingest.py` (ETL: Extract, Transform, Load)

| Function | Kya karta hai | Concept |
| --- | --- | --- |
| `fetch` | USGS API ko HTTP GET request bhejta hai aur CSV laata hai | REST API, query params, timeout, retry with exponential backoff |
| `clean` | Columns chunta hai, quarry blasts aur nulls hatata hai, duplicates hatata hai, time ko UTC mein badalta hai | Data cleaning, data types |
| `save` | Har mahine ki ek Parquet file mein merge karta hai | Partitioning, idempotency, upsert |
| `month_windows` | Backfill ko mahine-mahine tukdon mein todta hai | USGS ek query mein max 20,000 events deta hai |

**Khud se pucho:**
- Idempotent kya hota hai, aur yahan kyun zaroori hai? Jawab: Action fail hoke dobara chale ya same din do baar chale, to data double nahi hona chahiye.
- `keep="last"` kyun? Jawab: USGS baad mein magnitude update karta hai, isliye naya version rakhna hai.
- CSV ki jagah Parquet kyun? Jawab: Parquet columnar hai, compressed hai aur data types saath rakhta hai. Isliye ye chhota aur fast hai.

## 3. `db.py` + `sql/` (SQL)

DuckDB in-process database hai, server nahi chahiye. `read_parquet('data/events/*.parquet')` saari files ko ek table bana deta hai.

| Query | SQL concept |
| --- | --- |
| 01, 02 | WHERE, GROUP BY, ORDER BY, LIMIT |
| 03 | `SUM() OVER ()` se percentage of total |
| 04 | CTE (`WITH`), `LAG()` se month-over-month change |
| 05, 06 | `CASE WHEN`, bucketing |
| 07 | `ROW_NUMBER() OVER (PARTITION BY ...)` se "har group ka top-1" (bahut common interview sawaal) |
| 08 | Rolling average `ROWS BETWEEN 6 PRECEDING AND CURRENT ROW` |
| 09 | Grid binning with `FLOOR` |
| 10 | Data quality checks |

**Practice:** har query ka result pehle mann mein socho, phir chalao. Phir khud likho: "har saal ka top 3 sabse gehra (deepest) earthquake".

## 4. `analytics.py`

**Plate distance.** Plate boundary ek line hai, aur hume har earthquake se sabse paas ka boundary point chahiye. Line pe extra points daale (`_densify`), phir unhe **BallTree** mein rakha. BallTree ek tree data structure hai jo nearest-neighbour search fast karta hai: brute force mein O(n) lagta hai, isme lagbhag O(log n). Metric **haversine** hai, kyunki Earth gol hai aur lat/lon pe seedha Euclidean distance galat aata hai.

**3 findings, har ek ke saath statistical test:**
1. India trend: do counts ka comparison binomial test se. Agar total n events mein se recent wale 50/50 se bahut alag hain, to change real hai.
2. Plate distance vs magnitude: **Spearman** correlation. Ye rank-based hai, outliers se kam affect hota hai, aur relation ka linear hona zaroori nahi.
3. Deep vs shallow: **Mann-Whitney U** test. Magnitude normal distribution nahi hai, isliye t-test ki jagah ye non-parametric test liya.

Har finding mein p-value hai. **p < 0.05** ka matlab hai ki itna bada farak sirf chance se aana mushkil hai. Interview mein ye zaroor bolna ki **statistically significant hona aur practically important hona alag cheezein hain**.

**Aftershocks (DBSCAN).** DBSCAN density-based clustering hai, jise number of clusters pehle se batana nahi padta. Har event ko 3D point banaya: (x km, y km, time × 10 km/din). `eps = 50 km` aur `min_samples = 10`. Jo points cluster mein nahi aate unhe noise (-1) maana jaata hai.
- K-means kyun nahi? K-means mein k pehle se batana padta hai, aur ye noise handle nahi karta.

**Forecast.**
- Label: agle 7 din mein us 5° cell mein M4.5+ aayega ya nahi.
- Features: pichhle 7 din, 30 din aur 365 din ke counts, pichhle 30 din ka max magnitude, average depth, aur plate distance. Sab sirf **past** data se banaye hain (koi data leakage nahi, test isko check karta hai).
- **Baseline:** har cell ka historical rate. Model ki value tabhi hai jab woh baseline ko beat kare.
- **Time-based split:** random split se future ka data train mein aa jaata, jo cheating hoti.
- Metrics: positive rate bahut kam hai (imbalanced data), isliye accuracy misleading hai. Isliye PR-AUC, precision, recall aur F1 use kiye. `class_weight="balanced"` rare class ko zyada weight deta hai.
- **Asli data pe kya hua (interview story):**
    1. Pehla model (logistic regression, sirf recent counts) baseline se **haar gaya**: PR-AUC 0.46 vs 0.55.
    2. Kyun haara? Baseline har cell ki long-term activity jaanta tha, aur model ke paas woh information nahi thi.
    3. Fix: leak-free features add kiye: `n45_30d` aur `n45_365d`, yaani pichhle 30 aur 365 din mein M4.5+ ki ginti. Ye **prefix sum** se O(1) mein nikalte hain.
    4. Ek galat tareeka bhi try kiya: train labels se "rate" feature banana. Usse score badha, par ye **target leakage** tha, isliye use hata diya.
    5. Result: gradient boosting 0.562 vs baseline 0.547. Chhota sa farak, par honest hai.
    6. Permutation importance: sabse useful feature `n45_365d` hai, aur `n_7d` ka kaam lagbhag zero hai.
- **Gradient boosting kya hai:** bahut saare chhote decision trees, jisme har naya tree pichhle trees ki galtiyan sudharta hai. Ye non-linear patterns pakad leta hai, jo logistic regression nahi pakad sakta.

## 5. `app.py` (Streamlit)

`@st.cache_data(ttl=3600)` result ko 1 ghante tak cache karta hai, isliye har click pe data dobara load nahi hota. Sidebar ke filters ek pandas boolean mask banate hain. Map pe sirf top 5000 points dikhte hain, taaki browser hang na ho.

## 6. GitHub Actions

- `daily-ingest.yml`: cron se roz chalta hai, data laata hai, phir `check_quality.py` chalata hai. Quality check pass ho tabhi commit hota hai.
- `ci.yml`: har push pe 22 tests chalata hai.

## 7. Interview ke 3 standard sawaal (apne jawab yahan likho)

- **Hardest bug:** `[tumhara]`. Example: DuckDB timezone ki wajah se dates IST mein aa rahi thi, `SET TimeZone='UTC'` se fix hua.
- **X over Y kyun:** Parquet + DuckDB kyun, Postgres kyun nahi? Upar "Design decisions" padho.
- **Dobara banati to kya alag karti:** `[tumhara]`

## 8. Week-wise seekhne ka order

1. `ingest.py` + `pytest tests -k save`
2. `sql/` saari queries, ek-ek karke
3. `analytics.py`: pehle findings, phir DBSCAN, phir forecast
4. `app.py` + Actions, aur deploy
