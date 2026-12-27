# Zippto Night Owl: are late-night orders making or losing money?

India AI Open, Round 2, Data Analyst (Gen AI), Build.

**Answer: losing.** A night order loses ₹21.52 and a day order earns ₹97.17. Free delivery raised night orders 14.85% over eight weeks, but the lift fell from 37% in week one to 0% in week eight, while delivery was still free. Recommendation: charge the ₹25 fee, keep Bengaluru, give Mumbai four more weeks, pause Gurugram and Hyderabad.

- **Live dashboard:** https://zippto-night-owl-nihar335.streamlit.app
- **Report and CFO memo:** [report/Zippto_Night_Owl_Report.pdf](report/Zippto_Night_Owl_Report.pdf)
- **Answers to the 12 questions, with queries:** [ANSWERS.md](ANSWERS.md)

## Where to find each requirement

| Requirement | Where |
|---|---|
| M1 Data quality | `sql/01_clean.sql`, report section 1, dashboard "Data quality" |
| M2 Unit economics | `analysis/unit_economics.py`, report section 2, dashboard "Night P&L" |
| M3 The 12 questions | `sql/questions/`, `ANSWERS.md`, dashboard "12 answers" |
| M4 Experiment | `analysis/experiment.py`, report section 4, dashboard "Experiment" |
| M5 Dashboard | `streamlit_app.py`, `metrics.py` |
| M6 CFO memo | report, page 1 |
| M7 AI judgment | report section 6 |
| Bonus | `analysis/experiment.py` (day orders), `analysis/forecast.py`, `ask.py` (chat) |

## How it works

```
DATASET/*.csv -> sql/01_clean.sql -> data/*.parquet -> streamlit_app.py
                        |
                        +-> sql/questions/*.sql -> ANSWERS.md, outputs/ -> report PDF
```

DuckDB runs the SQL. `analysis/verify.py` recomputes all 12 answers in pandas from the raw CSV and fails if any differs.

## Run it

```
pip install -r requirements.txt
python run_all.py                    # rebuild everything, check it, make the PDF
streamlit run streamlit_app.py       # dashboard
```

To rebuild, first download the dataset (v1.1) from the Round 2 brief and unzip its CSV and JSON files into a folder named `DATASET/`. The raw files are not included here.

The PDF step needs Chrome or Edge. The dashboard and tests run from the files in the repo without the raw data.

## Definitions

- Night is 00:00 up to 04:00 IST. Launch is 28 September 2026, 00:00 IST.
- Net revenue = 22% × (GMV − discount) + delivery fee. Margin subtracts rider cost by hour, ₹7 packaging and, at night, ₹2,300 per open store per night.
- A refund takes the day or night of its original order, because refund rows are stamped six hours later.
