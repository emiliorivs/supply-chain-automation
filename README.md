# Supply Chain Automation: Delivery Delays and Inventory Reorder

[Versión en español](docs/README.es.md)

![Demo: Power Automate runs the Python pipeline, refreshes the Power BI dashboard and sends the weekly email](docs/demo.gif)

Every week a materials planner answers the same questions: which materials are about to
run out, what to buy and from which supplier, how much it will cost, and which suppliers
and shipping modes are running late. Doing it by hand means exporting SAP reports,
matching them in Excel, refreshing a dashboard and emailing the results.

This project does that whole routine with one command. Python validates the data and
calculates the reorder proposal, SQL Server stores it, Power BI shows it, and Power
Automate Desktop refreshes the dashboard and sends the weekly email with the PDF and
the Excel report attached.

## What it does

1. Validates the order data and stops if something is wrong.
2. Simulates SAP-style inventory, open purchase orders and goods receipts.
3. Applies reorder rules (ABC class, safety stock, reorder point, lead time) and builds
   a purchase proposal per supplier, plus an Excel report.
4. Loads everything into SQL Server in three layers: `raw` (source as it arrives), `dw`
   (star schema) and `rpt` (views that Power BI reads).
5. Generates the Power BI project (model and report) from Python, so the dashboard
   always matches the database.
6. Power Automate refreshes the dashboard, exports it to PDF and sends the email.

Each step is a separate script in `src/`. `ejecutar_todo.bat` runs them in order, stops
at the first failure and returns its exit code, so Power Automate knows when to stop.

### AI features

I added two features on top of the report, both using Azure OpenAI (gpt-4.1-mini):

- **Weekly analysis in the email.** The model gets the week's results, already
  calculated by Python, and writes 4 to 6 sentences with findings and recommendations.
  It does not calculate anything. Before the text goes into the email, code checks that
  every number in it appears in the data the model received. If one number doesn't
  match, the analysis is dropped and the email goes out without it.
- **Q&A agent for the planner.** A chat, in the terminal or on a local Streamlit page,
  that answers questions like "Which materials are at stockout risk?" or "When do the
  Smartwatch parts arrive?" with live data. The model never writes SQL: it can only
  call six fixed, parameterized queries, through a database user that can only read
  the `rpt` views.

The agent is not part of the weekly pipeline. Without Azure credentials, the pipeline
still runs and the email just skips the analysis.

## Real and simulated data

The order data is real: the DataCo Smart Supply Chain dataset from Kaggle, with 180,519
order lines from January 2015 to January 2018, including products, prices, shipping
modes, regions and delivery dates.

DataCo has no inventory or supplier data, so I simulate it in the style of SAP reports,
with a fixed random seed so every run gives the same result:

- 8 suppliers with their countries and lead times
- A stock snapshot by warehouse (MB52)
- Open purchase orders in transit (ME2N)
- One year of goods receipts with promised and actual dates (MB51)

The delivery delay analysis uses only real data. The inventory numbers show how the
method works, not a real operation. The products are sporting goods and electronics,
but the same method applies to an automotive plant.

## Key results

- 62,897 orders analyzed: 57.3% arrived late, and First Class was late every time.
- 118 materials: 22 critical, 16 to reorder and 18 at risk of a stockout.
- $188,789 to buy in 36 purchase requisitions (3,767 units).
- Only 20 of the 22 critical materials get a requisition. The other 2 are already
  covered by a purchase order in transit (20 critical + 16 to reorder = 36).
- Only 3 of the 8 suppliers meet the 90% on-time target. The two worst are at 50.9%
  and 58.8%.
- A full pipeline run went from about 70 s to about 28 s, thanks to a Parquet cache
  and loading SQL Server only when the data changed.
- AI cost: about 0.002 USD for the weekly analysis and 0.001 to 0.003 USD per agent
  question.

## Screenshots

Power BI, delivery delays page:

![Power BI dashboard, delivery delays page](docs/dashboard_retrasos.png)

Power BI, inventory and reorder page:

![Power BI dashboard, inventory and reorder page](docs/dashboard_inventario.png)

Excel report, summary sheet:

![Excel report summary sheet with KPI cards](docs/reporte_reorden_y_retrasos.png)

SQL Server with the `raw`, `dw` and `rpt` schemas:

![SQL Server Object Explorer with the raw, dw and rpt schemas](docs/sql_esquemas.png)

Power Automate Desktop flow:

![Power Automate Desktop flow](docs/power_automate.png)

Weekly email with the PDF and Excel attached:

![Weekly email with PDF and Excel attachments](docs/correo.png)

Planner agent on the Streamlit page:

![Streamlit page of the planner agent answering what to order this week](docs/agente.png)

## How to run it

You need Windows with Python 3.11+, SQL Server Express (instance `localhost\SQLEXPRESS`
with Windows authentication), ODBC Driver 17 or 18 for SQL Server, and Power BI Desktop.

1. Clone the repository and install the dependencies:
   ```
   git clone https://github.com/emiliorivs/supply-chain-automation.git
   cd supply-chain-automation
   pip install -r requirements.txt
   ```
2. Download the DataCo dataset from Kaggle (search for "DataCo SMART SUPPLY CHAIN FOR
   BIG DATA ANALYSIS") and copy `DataCoSupplyChainDataset.csv` into `datos/`.
3. Run `ejecutar_todo.bat`. It writes a log for each run in `logs/`. You can also run
   each step on its own with `python src/<script>.py`.
4. Open `powerbi/Dashboard_SupplyChain.pbip` in Power BI Desktop and click Refresh. The
   first time, choose Windows > Use my current credentials and accept the unencrypted
   connection prompt (it's a local instance).

If your SQL Server instance has a different name, change `SERVIDOR_SQL` in
`src/config.py`.

The AI features, the agent's database users, the tests and the Power Automate flow
each need a few extra steps. They are covered in the technical details (in Spanish):

- [Setting up the AI features](docs/detalles_tecnicos.md#configurar-las-funciones-de-ia)
- [Tests](docs/detalles_tecnicos.md#pruebas)
- [Power Automate Desktop](docs/detalles_tecnicos.md#power-automate-desktop)

The same document explains the code structure, the database, the AI checks and the
reorder formulas.

## Tech stack

- Python 3.11: pandas, NumPy, openpyxl, pyodbc, pyarrow, pytest, ruff
- SQL Server Express and T-SQL
- Power BI (PBIP project with a TMDL model and PBIR report) and DAX
- Azure OpenAI with structured outputs and function calling
- Streamlit
- Power Automate Desktop

## Project structure

```
├── ejecutar_todo.bat   runs the whole pipeline (Power Automate calls it)
├── src/                Python code: pipeline steps, AI analysis and agent
├── sql/                practice queries and setup scripts for the agent's database users
├── pruebas/            tests for the agent's tools and AI test cases
├── powerbi/            Power BI project (model and report)
├── docs/               technical details, Power Automate flow and screenshots
└── datos/              the DataCo CSV goes here (not in the repository)
```

Running the pipeline also creates `salidas/` (SAP-style files, Excel report and email
body), `reportes/` (dashboard PDFs) and `logs/`.

## Future improvements

- Connect to a real SAP system instead of the simulated MB52, ME2N and MB51 files,
  using RFC/BAPI, OData or scheduled report exports. The rest of the pipeline would
  keep the same file formats.
- Forecast demand per material, with seasonality and trend, instead of using the
  historical average, and size the safety stock with the forecast error.
