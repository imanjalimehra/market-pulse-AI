# MarketPulse AI interview preparation

## 30-second overview

I built MarketPulse AI to test whether financial news sentiment helps forecast short-term NSE stock prices. It aligns timestamped headlines to trading sessions, scores them with FinBERT in historical mode, and compares ARIMA and SARIMAX against a last-close baseline. The dashboard shows forecasts, intervals, and rolling backtest results. A synthetic Reliance demo makes the workflow reproducible without credentials.

## One-minute overview

The project starts with historical OHLCV and timestamped financial text. I normalize and deduplicate articles and posts, then use FinBERT probabilities to calculate positive minus negative tone. I smooth that signal with EWMA, preserve a separate coverage flag, and attach each story to the first eligible close. For example, Friday after-close news is unavailable to a Friday-origin forecast. I use a chronological split to fit ARIMA and SARIMAX and compare both with a naive baseline on the same 1-, 5-, and 10-session targets. Flask, SQLite and Plotly make the forecasts, news sources and diagnostics explorable. On the synthetic demo, sentiment lowered RMSE at 1 and 10 sessions and raised it at 5. I would need an independently collected point-in-time archive to test the same claim on real markets.

## Three-minute overview

I started with a business question. Can the tone investors read about a company improve a short-term price forecast? I picked Reliance Industries as a case study and built adapters for Yahoo Finance daily market data, configured RSS/Atom feeds, optional X recent search, and historical CSV. A deterministic demo offers a full walkthrough when providers or model weights are unavailable.

The challenge is that market bars and documents have different shapes and timing. I validate prices, preserve adjusted close where supplied, and calculate return, volatility, RSI and other indicators. For text I normalize HTML and links, preserve the meaningful word order, and hash content to detect duplicates. FinBERT outputs probabilities for positive, negative and neutral. I subtract negative probability from positive to measure signed tone. TF-IDF and NMF surface recurring topics for exploration. A timestamp joins the document to the first observed close at or after publication, in Asia/Kolkata. At the forecast origin I use only already eligible text. A feature flag differentiates days without observations from genuine neutral scores.

My first benchmark simply repeats the most recent close. My ARIMA model uses log prices. SARIMAX adds the previous-session EWMA sentiment and coverage flag. I fit both on the initial chronological training window, then update their states using only observations available at each forecast date. For a multi-session forecast, I carry the last known exogenous values forward, rather than loading the realized values from the future. I compare MAE, RMSE, MAPE and direction at matching origins and horizons. I also trained a control without sentiment at the same order as SARIMAX so I could isolate the input change.

In the six-month demo, each horizon uses 18 matched origins. The one-session RMSE was ₹15.44 with sentiment versus ₹15.81 for ARIMA. At five sessions it was ₹35.81 versus ₹35.63, and at ten sessions it was ₹41.40 versus ₹41.52. I report all three results. The demo prices and text are simulated and their relationship is deliberately planted, so my result verifies the experiment design. A real study would need point-in-time headlines, wider coverage, corporate-action handling, and longer forward holdouts.

I served the pipeline through Flask and Plotly. SQLite stores validated historical inputs, inference results and forecast runs. Reported progress comes from a local job worker, letting users browse while tasks run. A recruiter can follow the path from publication time to prediction, test hypothetical sentiment scenarios, and export the measured comparison.

## Interview questions and answers

### Architecture, Flask, Python and SQL

1. **What is the project's main question?** Does text sentiment improve future closing-price prediction compared with price-only models on matched forecast dates?
2. **What moves through the architecture?** Price data and text flow through separate ingestion modules, meet at the session-alignment layer, and feed analytics or forecasts through a Flask API.
3. **Why Flask?** It provides explicit JSON and CSV routes, server-rendered templates, and control over how the browser interacts with background jobs.
4. **What is an app factory?** A function that constructs and configures a Flask app. Tests can supply a separate database path.
5. **What does Jinja do?** It renders page structure on the server and escapes text by default. JavaScript fills data panels from JSON.
6. **How does a long model job work?** A thread-pool task records status and writes the result to SQLite. The client polls the endpoint.
7. **Why use one Gunicorn worker process?** Job state, cached data and write tokens are process-local. Threads let one process serve overlapping requests.
8. **Why SQLite?** It is a local transactional database with no separate database server to run for a portfolio demo.
9. **What does SQLAlchemy add?** Typed table definitions, transaction scopes and parameterized queries let application code avoid constructing SQL from user input.
10. **What is a composite key here?** The pair of company and date uniquely identifies an historical price bar.
11. **How are duplicate updates handled?** New price rows insert or update the same identity. Text identity conflicts preserve the first imported record.
12. **Why store sentiment separately?** A classifier version can be associated with the same normalized text without duplicating content or mixing models.
13. **How do you invalidate a forecast?** The key includes code version, dataset mode, company, period and a deterministic feature fingerprint.
14. **Where do secrets live?** In environment variables loaded from a local .env file excluded from versioned source.
15. **How do you test without keys?** The demo uses deterministic simulated data. Provider and model adapters can be exercised with fixture responses.
16. **Why use pandas instead of Python loops for all features?** Rolling means, date indexing and aggregation map directly to pandas operations and are easy to audit.
17. **What is the role of NumPy?** It provides numeric arrays for statsmodels, stable seeded generation and vectorized error calculations.
18. **When is a source considered stale?** Compare its latest observed date and database refresh timestamp with the intended coverage date.

### NLP and data preparation

19. **What is FinBERT?** A pretrained BERT-family classifier specialized for financial sentiment and used here for positive, negative and neutral probabilities.
20. **What is tokenization?** Converting input text to the sequence of token IDs accepted by the model. FinBERT uses its own tokenizer.
21. **Why preserve punctuation and word order?** Negation and context can reverse the meaning of apparently positive keywords.
22. **What is the continuous score?** Positive probability minus negative probability, bounded from −1 to +1.
23. **How do you handle label order?** Read the class index-to-label mapping from model configuration and reorder softmax probabilities.
24. **Why run batched inference?** It amortizes tokenization and model overhead across short texts while controlling CPU memory.
25. **What is the difference between a zero score and a missing observation?** Zero is a valid tone value, while missing means no scored document. The coverage flag preserves the distinction.
26. **What is TF-IDF?** A weighted representation that emphasizes terms common in a document and less common across the collection.
27. **Does TF-IDF feed FinBERT?** FinBERT consumes its own contextual token representation. TF-IDF is used for exploration and NMF.
28. **What is a bigram?** A pair of adjacent terms, useful for concepts such as “operating margin.”
29. **Why use NMF?** Nonnegative topic weights yield interpretable combinations of terms and document-to-topic strengths on a nonnegative TF-IDF matrix.
30. **Are NMF topics manually assigned?** Topic terms come from matrix component loadings. A document takes its strongest component.
31. **How do you detect duplicates?** Hash case-folded normalized text. Semantic or paraphrased duplicates may still remain.
32. **Can X recent search produce a multi-year training archive?** Historical study requires an independently sourced archive or permitted CSV. The adapter fetches recent posts.
33. **What biases can financial headlines introduce?** Publishers select what to cover, popular firms get more coverage, headlines can be revised, and domain-specific tone may generalize poorly.

### Time series, metrics and market interpretation

34. **Why convert timestamps to a common timezone?** Correctly comparing publication instants with exchange close times prevents later text from being used at earlier origins.
35. **How do weekends and holidays work?** An item rolls forward to the first eligible observed close, including when the next calendar day has no price bar.
36. **What is EWMA?** A smoothed signal that combines an observation with its preceding weighted average. Here the latest observed score has weight 0.25.
37. **Why lag sentiment?** The close being predicted must never use information that only becomes available during or after its session.
38. **What is look-ahead bias?** Any use of future information that would not have been available when the forecast decision was made.
39. **Why not use a random split?** Time ordering is fundamental. Random splits let future observations affect model fitting and can exaggerate performance.
40. **What is a naive price forecast?** A forecast that uses the origin close for every future target. It makes a useful random-walk comparator.
41. **What do ARIMA's p, d and q mean?** AR lags, differencing order, and lagged forecast error terms, respectively.
42. **What does the ADF test check?** Its null is a unit root. In this app the training p-value guides whether to use one difference.
43. **What do ACF and PACF show?** ACF shows total lag association. PACF controls for intermediate lags.
44. **What is AIC?** An in-sample fit criterion penalized by the number of model parameters. Use it only inside the initial training window here.
45. **What does SARIMAX add in this project?** Exogenous previous-session EWMA sentiment and a coverage flag. The seasonal component is disabled.
46. **How are unknown future inputs handled?** Freeze the latest known feature vector across the horizon or use a clearly marked hypothetical scenario.
47. **What is a rolling-origin backtest?** Move the forecast origin forward through the test segment, updating state only as observations become available.
48. **Why match forecast origins?** Models should face identical dates and shocks so they can be compared on the same sample.
49. **What is the same-order ablation?** Re-estimate the SARIMAX order without EWMA and coverage, then compare errors using the same dates.
50. **How do MAE and RMSE differ?** MAE averages absolute errors. RMSE squares them before averaging and is more sensitive to large misses.
51. **How do you calculate MAPE?** Average absolute error divided by actual price, multiplied by 100.
52. **How is directional accuracy defined?** Match the sign of the actual and predicted price change from the origin. Flat is its own category, so a flat forecast can get zero on a sample that always moves.
53. **Why forecast log prices?** Logs provide a positive price after exponentiation and often stabilize proportional variation.
54. **What is a prediction interval?** A model-based range for future observations, conditional on the estimated process and assumed inputs.
55. **What does Ljung–Box tell you?** Whether remaining forecast errors are correlated across short lags.
56. **What does Jarque–Bera tell you?** Whether residual skewness and kurtosis differ from the values expected under a normal distribution.
57. **What are annualized volatility and drawdown?** Volatility scales recent daily return dispersion by the square root of 252. Drawdown measures the drop from a prior running peak.
58. **How are Pearson and Spearman different?** Pearson measures linear association. Spearman uses ranks to measure monotone association.
59. **Did sentiment improve performance?** For the synthetic benchmark, it lowered one- and ten-session RMSE and increased five-session RMSE. There is no measured real-data conclusion.
60. **What would you improve?** Capture point-in-time archives, manage corporate actions and calendar exceptions, then repeat a larger forward evaluation across multiple companies and market regimes.
