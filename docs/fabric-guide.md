# Fabric and Power BI: click-by-click

How the final tables get from the laptop into a Microsoft Fabric lakehouse, a semantic model and
a Power BI report. Takes about an hour the first time. Fabric's menus move around; if a button
has a slightly different name, look for the closest one.

## 0. Export the tables (laptop)

```powershell
uv run python src/export_marts.py
```

This writes 12 Parquet files (about 100 MB) to `data/export/`. Run it after the pipeline, so
the marts are current.

| File | One row per | Used for |
| --- | --- | --- |
| `dim_vehicle` | make × model × model year (`vehicle_key`) | Filters |
| `dim_part` | part class (19, plus `other` for recalls) | Filters |
| `dim_date` | day, 2007–2026 | Time axes |
| `fact_complaints` | complaint, with NHTSA's parts, the baseline's predicted parts and the text | Counts, drill-down, classifier |
| `fact_complaint_parts` | complaint × part | Links complaints to parts |
| `fact_recalls` | recall campaign × vehicle × part | Recall counts |
| `fact_alerts` | alert episode, with its outcome and backtest period | Alert explorer |
| `backtest_results` | detector × matching × period | Backtest page |
| `volume_vs_recall` | volume level (1, 3, 5, 10, 20 complaints in 4 weeks) | Headline page |
| `classifier_summary`, `classifier_per_class` | model × scope (× part) | Classifier page |
| `export_info` | the export: time, commit, data date | "Data up to" card |

Notes on the alerts:
- An alert's `outcome` uses the recalls known today.
- Alerts in the year before the newest data are `Too early to tell`.

## 1. Lakehouse

1. Open [app.fabric.microsoft.com](https://app.fabric.microsoft.com) and go to your workspace.
2. Click **+ New item** → **Lakehouse**.
3. Name it `car_defects` and click **Create**.
   - If you see a **Lakehouse schemas** checkbox, leave it **unchecked**. "Load to Tables" is
     simplest without schemas.

## 2. Upload the files

1. In the lakehouse **Explorer** on the left, hover over **Files**, click **…** →
   **New subfolder**, and name it `export`.
2. Hover over the `export` folder, click **…** → **Upload** → **Upload files**.
3. Pick all 12 `.parquet` files from `C:\dev\car-defect-early-warning\data\export\` and click
   **Upload**.
4. Wait until all 12 show as done. `fact_complaints` is the big one, at about 97 MB.

## 3. Turn the files into tables

**Option A, by clicking (12 times):**
1. Open the `export` folder.
2. On a file, click **…** → **Load to Tables** → **New table**.
3. Keep the suggested name (for example `dim_vehicle`) and click **Load**.
4. Repeat for each file.

**Option B, one notebook cell (faster):**
1. Click **Open notebook** → **New notebook**. The lakehouse is attached.
2. Paste this into the first cell and click **Run**:

   ```python
   for f in notebookutils.fs.ls("Files/export"):
       if f.name.endswith(".parquet"):
           name = f.name.removesuffix(".parquet")
           spark.read.parquet(f.path).write.mode("overwrite").format("delta").saveAsTable(name)
           print(name, spark.table(name).count())
   ```

**Check:** under **Tables** you see 12 tables. Click `fact_complaints`: it has 391,758 rows.

## 4. Semantic model

1. In the lakehouse, click **New semantic model** on the top ribbon.
2. Name it `car_defects_model`, select **all 12 tables**, and click **Confirm**. The model
   opens in the browser. It is a Direct Lake model, so it reads the Delta tables directly and
   needs no import refresh.

### 4a. Relationships

Drag a column from the "one" table onto the matching column of the "many" table. A dialog
opens.
- Check that **Cardinality** says **One to many (1:\*)**.
- Leave **Cross-filter direction** on **Single**, except for relationship 8.
- Click **Save** (or **OK**).

| # | From (one) | To (many) | Cross-filter |
| --- | --- | --- | --- |
| 1 | `dim_vehicle[vehicle_key]` | `fact_complaints[vehicle_key]` | Single |
| 2 | `dim_vehicle[vehicle_key]` | `fact_recalls[vehicle_key]` | Single |
| 3 | `dim_vehicle[vehicle_key]` | `fact_alerts[vehicle_key]` | Single |
| 4 | `dim_part[part_class]` | `fact_complaint_parts[part_class]` | Single |
| 5 | `dim_part[part_class]` | `fact_recalls[part_class]` | Single |
| 6 | `dim_part[part_class]` | `fact_alerts[part_class]` | Single |
| 7 | `dim_part[part_class]` | `classifier_per_class[part_class]` | Single |
| 8 | `fact_complaints[odino]` | `fact_complaint_parts[odino]` | **Both** |
| 9 | `dim_date[date]` | `fact_complaints[received_date]` | Single |
| 10 | `dim_date[date]` | `fact_recalls[report_received_date]` | Single |
| 11 | `dim_date[date]` | `fact_alerts[alert_date]` | Single |

Why relationship 8 is **Both**:
- One complaint can name several parts, so complaints link to parts through
  `fact_complaint_parts`.
- "Both" lets a part filter reach the complaints. Selecting "brakes" then shows only
  complaints that name brakes.
- It is the only two-way relationship, so no filter path is ambiguous.

`backtest_results`, `volume_vs_recall`, `classifier_summary` and `export_info` stay unlinked. They are
small results tables.

### 4b. Column settings

- **Stop numbers from being summed:** click each of these columns and, in **Properties**, set
  **Summarize by** to **None**:
  - `dim_vehicle[model_year]`
  - `volume_vs_recall[min_complaints_4_weeks]`
  - `fact_alerts[alert_id]`
- **Format as percentages:** set **Format** to **Percentage** with 1 decimal for these columns:
  - `volume_vs_recall[part_level_rate]` and `[vehicle_level_rate]`
  - `backtest_results[precision]`, `[chance_precision]` and `[recall]`
- **Date table (optional):** select `dim_date` → **Mark as date table** → pick the `date` column.

### 4c. Measures

**To add one:**
1. Select the table named in the list below.
2. Click **New measure**.
3. Paste the line and press Enter.

**Formatting:**
- Percent measures: set **Format** to **Percentage** in Properties.
- Counts: set **Format** to **Whole number**.

On `fact_complaints`:

```dax
Complaints = DISTINCTCOUNT(fact_complaints[odino])
```
```dax
Unknown-part complaints = CALCULATE([Complaints], fact_complaints[has_known_part] = FALSE())
```

On `fact_recalls`:

```dax
Recall campaigns = DISTINCTCOUNT(fact_recalls[campaign_number])
```

On `fact_alerts`:

```dax
Alerts = COUNTROWS(fact_alerts)
```
```dax
Alerts followed by recall = CALCULATE([Alerts], fact_alerts[outcome] = "Recall within 365 days")
```
```dax
Alert hit rate = DIVIDE([Alerts followed by recall], CALCULATE([Alerts], fact_alerts[outcome] <> "Too early to tell"))
```
```dax
Median days to recall = MEDIAN(fact_alerts[days_to_recall])
```

On `export_info`:

```dax
Data up to = SELECTEDVALUE(export_info[data_up_to])
```

**Check (after section 5, on a page with these filters):**
- Filter `fact_alerts[backtest_period]` to `Report 2022 onward` and `fact_alerts[detector]` to
  `ewma`.
- **Alerts** should show 3,798 and **Alert hit rate** about 8.7%: the backtest's numbers.
- **Unknown-part complaints** should show about 34,000 (data up to 2026-11-24).

## 5. Report

1. Open the semantic model (from the workspace list).
2. Click **Create report** → **Start from scratch** (or **Explore this data** → **Create a
   blank report**).
3. Build the pages below.

**How to build a visual:**
1. Click the visual type in the **Visualizations** pane.
2. Tick or drag fields from the **Data** pane into its wells.
3. Use **Add text box** on the ribbon for notes.
4. Rename a page by double-clicking its tab.

### Page 1: Overview

- **Cards** (one card per measure): **Complaints**, **Recall campaigns**, **Alerts**, **Data
  up to**.
- **Line chart:**
  - X-axis: `dim_date[year_month]`
  - Y-axis: **Complaints**
  - Visual filter: `dim_date[year]` ≥ 2014
- **Bar chart:**
  - Y-axis: `dim_part[part]`
  - X-axis: **Complaints**
  - Sorted by Complaints, descending (**…** → **Sort axis**).
- **Slicers:**
  - `dim_vehicle[make]`: set **Slicer settings → Style** to **Dropdown**.
  - `dim_vehicle[model_year]`
- **Text box:** "Vehicle complaints to NHTSA, model years 2015–2027, by the date NHTSA received
  them."

### Page 2: Volume predicts recalls (the headline)

- **Clustered column chart:**
  - X-axis: `volume_vs_recall[min_complaints_4_weeks]`. In **Format → X-axis**, set
    **Type** to **Categorical**.
  - Y-axis: `part_level_rate`, aggregated as **Sum** (each bar has one row).
  - Turn on **Data labels**.
- **Table:** `min_complaints_4_weeks`, `part_level_rate`, `vehicle_level_rate`,
  `group_weeks`.
- **Text box:** "Weeks of 2022–2025 with N or more complaints in 4 weeks for one make, model,
  model year and part. Share followed by a same-part recall within 365 days: 5% at 1+, 22% at
  20+. Weeks in the year after a recall of the same group are left out. This is a description,
  not a tested detector."

### Page 3: Backtest (the honest negative result)

- **Page filter:** `backtest_results[period]` = `Report 2022 onward`.
- **Table:** `detector`, `matching`, `settings`, `alerts`, `precision`, `chance_precision`,
  `recall`, `median_lead_days`, `false_alarms_per_month`.
- **Clustered bar chart:**
  - Y-axis: `detector`
  - X-axis: `precision` and `chance_precision` (both **Sum**)
  - Visual filter: `matching` = `Same part`
- **Text box:** "Thresholds tuned on 2018–2021, scored once on 2022 onward, nothing retuned.
  EWMA and CUSUM alerts are followed by a recall about as often as a random week with the
  same minimum volume (chance precision)."

### Page 4: Alert explorer (drill-down)

- **Slicers** (Dropdown style):
  - `dim_vehicle[make]`, `dim_vehicle[model]`, `dim_vehicle[model_year]`
  - `dim_part[part]`
  - `fact_alerts[detector]`, `fact_alerts[outcome]`
- **Cards:** **Alerts**, **Alert hit rate**, **Median days to recall**.
- **Table** of alerts:
  - Columns: `fact_alerts[alert_date]`, `dim_vehicle[vehicle]`, `dim_part[part]`,
    `fact_alerts[detector]`, `fact_alerts[complaints_last_4_weeks]`, `fact_alerts[outcome]`,
    `fact_alerts[next_recall_campaign]`, `fact_alerts[days_to_recall]`.
  - Set `alert_date` to show the value itself, not a date hierarchy: in the well, click its
    arrow and choose `alert_date`.
- **Line chart:**
  - X-axis: `dim_date[week_start]`
  - Y-axis: **Complaints**
  - Visual filter: `dim_date[year]` ≥ 2014
  - Shows complaints per week for whatever the slicers select.
- **Table** of complaints: `fact_complaints[received_date]`, `odino`, `nhtsa_parts`,
  `predicted_parts`, `complaint_text`.
- **For the screenshot,** pick an example:
  - make `JEEP`, model `GLADIATOR`, model year `2021`, part `Engine`.
  - EWMA alerted on 2022-01-17 with 20 complaints in 4 weeks, and recall 22V767000 followed
    269 days later.
  - Most alerts are false alarms (page 3), so caption it as one example.

### Page 5: Part classifier

- **Table** from `classifier_summary`: `scope`, `model`, `complaints`, `macro_f1`,
  `micro_f1`, `exact_match`, `usd_per_1000_complaints`.
- **Clustered bar chart:**
  - Y-axis: `dim_part[part]`
  - X-axis: `classifier_per_class[f1]` (Sum)
  - Legend: `classifier_per_class[model]`
  - Visual filter: `classifier_per_class[scope]` = `All 2,000`
- **Card:** **Unknown-part complaints**, the complaints NHTSA tagged only as unknown, which
  only the classifier can tag.
- Not shown on purpose: agreement on all complaints. Most of them are the baseline's own
  training data, so it would look better than the held-out score in the table.
- **Text box:** "Scores are agreement with NHTSA's part field on 2,000 held-out complaints, not
  'correct part'. Sonnet only on the 1,594 it answered before the API credit ran out."

**Last steps:**
- **File → Save** as `Car defect early warning`.
- Give every page a title text box. Use one accent colour: **View → Themes**, pick a plain
  one.

## 6. Refreshing later

1. Re-run the pipeline and `src/export_marts.py`.
2. Upload the files again, replacing the old ones.
3. Reload the tables: **Load to Tables → Existing table → Overwrite**, or run the notebook cell
   again.
4. The Direct Lake model picks up the new data. You don't need to rebuild the report.

## 7. Screenshots to take (the Fabric trial ends, these stay)

Save them in `docs/Screenshots/` with these names.
- **Size:** keep each under 1 MB, because the pre-commit size check blocks larger files.
- **Format:** PNG, cropped to the content, or JPG if a PNG is too big.

| # | File | What to capture |
| --- | --- | --- |
| 1 | `01-lakehouse-tables.png` | Lakehouse Explorer with the 12 tables, `fact_complaints` open in the preview |
| 2 | `02-semantic-model.png` | Model diagram view with all relationships visible (arrange tables so lines do not cross much) |
| 3 | `03-report-volume.png` | Page 2, the headline chart |
| 4 | `04-report-backtest.png` | Page 3, precision vs chance |
| 5 | `05-report-alert-explorer.png` | Page 4 filtered to the 2021 Jeep Gladiator engine example |
| 6 | `06-report-classifier.png` | Page 5 |
| 7 | `07-report-overview.png` | Page 1 |
| 8 | `08-airflow-dag.png` | Airflow UI (local, `http://localhost:8080`): the DAG's graph view after a successful run, all 7 tasks green |
| 9 | `09-ci-green.png` | GitHub Actions: a green CI run with its jobs |

For the 1–2 minute demo video, record the report pages in this order: 2, 3, 4, 5.
- Pages 2 and 3: say the headline, then the negative result.
- Page 4: click through the Jeep example.
- Page 5: the classifier.

Use the Windows Game Bar (**Win + Alt + R**) or Clipchamp to record.
