# Model methodology

## Sentiment and topics

FinBERT turns a tokenized sequence into three logits. Softmax divides each exponentiated logit by the sum of all exponentiated logits. The output mapping comes from the model config. The highest probability supplies the label, and P(positive) minus P(negative) yields a continuous score on [−1, +1]. A near-zero score can reflect neutral probability or similarly weighted positive and negative probabilities.

The demo lexicon counts positive and negative cues, gives neutral a fixed weight, and normalizes them. Those values serve as simulation features. Context and word order are preserved for FinBERT. Separately, the topic pipeline uses English unigrams and bigrams, removes stop words, and performs TF-IDF. Term weights consider both local frequency and corpus rarity. NMF factors the document-by-term matrix into document-topic and topic-term matrices. The strongest document-topic weight determines the assigned topic, which is described by the component's two highest-loading terms.

## Information available at each origin

Convert timestamps to UTC and binary-search the observed market-session cutoffs. Assign each item to the first eligible close. Weekend, holiday and after-close articles roll forward. The app can list articles after the last close; those articles remain outside market aggregations until eligible.

Let S(t) be mean tone for a session. The EWMA updates as E(t) = 0.25 × S(t) + 0.75 × E(t−1) for observed values. On missing sessions it carries the last known value while the coverage flag is zero. Target session t uses sentiment features from t−1. Leading missing EWMA values are zero-filled only for model input, with missing coverage retained. Pearson and Spearman correlations pair available sentiment with later returns and report sample counts. They describe linear and monotonic association, respectively.

## Forecasts and tests

- **Naive** repeats the last close at every horizon.
- **ARIMA** uses past log closes, differencing and lagged forecast errors. ADF tests the unit-root null on the initial training window and selects d = 1 when p ≥ 0.05. ACF and PACF summarize lag dependence on the transformed training scale.
- **SARIMAX** uses a nonseasonal state-space model with lagged EWMA and a coverage indicator. Each model searches five bounded p/q pairs with fixed differencing and no trend. AIC selects among converged fits. The matched-order control removes exogenous inputs while retaining the SARIMAX order.
- **Scenarios** replace the forward EWMA/coverage vector with a fixed score and observed coverage. The default freezes the last observed feature vector. The bearish, neutral and bullish alternatives set tone to −0.60, 0, and +0.60.
- **Intervals** are 95% conditional log-price intervals exponentiated to rupees. Exponentiating the log mean yields a median forecast under a Gaussian log model. The default intervals omit uncertainty about future text and parameters.

Train on the first 80% of up to 650 sessions. Update state sequentially with realized prices and previously available predictors while keeping parameters fixed. Evaluate every model at identical origins and target horizons. The last eligible evaluation origin has later realized closes for all three horizons. Descriptive topic and correlation results do not enter training.

| Measure | Meaning |
| --- | --- |
| MAE | Mean of absolute INR errors |
| RMSE | Square root of mean squared INR errors |
| MAPE | Mean absolute error divided by realized price, recorded as a percentage |
| Directional accuracy | Share of target moves matching the predicted move sign from the forecast origin. Flat is a separate outcome |
| Ljung–Box | Tests short-lag autocorrelation of one-session errors |
| Jarque–Bera | Tests deviations from Gaussian skewness and kurtosis |
| Same-order ablation | Compares SARIMAX to the matched order with sentiment and coverage removed |

Provider revisions, headline editing and retrospective data selection can alter what a real observer would have seen. A point-in-time archive and prospective validation are needed to draw conclusions for real markets.
