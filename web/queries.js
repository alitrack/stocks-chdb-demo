export default [
  {
    "id": "q01",
    "sql": "SELECT\n    subtractDays(toDate32(date), toDayOfWeek(date)-1) AS week,\n    floor(toFloat64(sum(toInt64(price*1000))) / (1000*count()) * 100 + 0.5) / 100 AS avg_price,\n    max(high) AS peak\nFROM stocks_daily\nWHERE symbol = @@symbol@@\nGROUP BY week\nORDER BY week",
    "files": "daily_sym",
    "expectRows": 1931,
    "params": {
      "symbol": {
        "default": "IBM",
        "pattern": "[A-Z0-9^.\\-]{1,8}"
      }
    }
  },
  {
    "id": "q02",
    "sql": "SELECT\n    d.symbol,\n    any(s.name) AS company,\n    min(d.date) AS first_day,\n    max(d.date) AS last_day,\n    count(*) AS trading_days,\n    floor(count(*) / dateDiff('year', min(d.date), max(d.date) + 1) + 0.5) AS days_per_year\nFROM stocks_daily d\nLEFT JOIN stocks_symbols s USING (symbol)\nGROUP BY d.symbol\nHAVING count(*) > 5000\nORDER BY trading_days DESC, d.symbol",
    "files": "daily_all",
    "expectRows": 300,
    "params": {}
  },
  {
    "id": "q03",
    "sql": "SELECT\n    symbol,\n    prev_close,\n    price AS close,\n    round(toFloat64(price - prev_close) / toFloat64(prev_close) * 100, 1) AS pct_change\nFROM (\n    SELECT\n        symbol,\n        date,\n        price,\n        lag(toNullable(price)) OVER (PARTITION BY symbol ORDER BY date) AS prev_close\n    FROM stocks_daily\n    WHERE date BETWEEN DATE '1987-10-15' AND DATE '1987-10-20'\n)\nWHERE date = DATE '1987-10-19' AND prev_close > 1\nORDER BY pct_change ASC",
    "files": "daily_all",
    "expectRows": 328,
    "params": {}
  },
  {
    "id": "q04",
    "sql": "SELECT\n    markets,\n    count(*) AS symbols,\n    round(100 * count(*) / sum(count(*)) OVER (), 1) AS pct\nFROM (\n    SELECT symbol, concat('[', arrayStringConcat(arraySort(groupArray(market)), ','), ']') AS markets\n    FROM stocks_listings\n    GROUP BY symbol\n)\nGROUP BY markets\nORDER BY symbols DESC",
    "files": "none",
    "expectRows": 7,
    "params": {}
  },
  {
    "id": "q05",
    "sql": "SELECT\n    toString(toDateTime(time)) AS time,\n    price,\n    volume AS cumulative_volume,\n    toInt64(volume) - lag(toNullable(toInt64(volume))) OVER (ORDER BY time) AS traded,\n    ask,\n    bid\nFROM stocks_intraday\nWHERE symbol = @@symbol@@ AND CAST(time AS DATE) = DATE @@date@@\nORDER BY time",
    "files": "intraday_symdate",
    "expectRows": 12,
    "params": {
      "symbol": {
        "default": "AABVF",
        "pattern": "[A-Z0-9^.\\-]{1,8}"
      },
      "date": {
        "default": "2011-01-03",
        "pattern": "\\d{4}-\\d{2}-\\d{2}"
      }
    }
  },
  {
    "id": "q06",
    "sql": "SELECT\n    year,\n    count(*) AS companies,\n    round(avg(quotes)) AS mean_quotes,\n    quantileExactInclusive(0.5)(quotes) AS median_quotes,\n    max(quotes) AS busiest,\n    countIf(quotes < 100) AS quoted_under_100_times\nFROM stocks_intraday_symbols\nGROUP BY year\nORDER BY year",
    "files": "none",
    "expectRows": 4,
    "params": {}
  },
  {
    "id": "q07",
    "sql": "SELECT\n    toHour(time) AS hour,\n    count(*) AS quotes\nFROM stocks_intraday\nGROUP BY hour\nORDER BY hour",
    "files": "intraday_all",
    "expectRows": 14,
    "params": {}
  },
  {
    "id": "q08",
    "sql": "SELECT * FROM (\n    SELECT 'daily prices' AS part, count(*) AS n_rows, CAST(min(date) AS String) AS first, CAST(max(date) AS String) AS last FROM stocks_daily\n    UNION ALL\n    SELECT 'intraday quotes', count(*), CAST(CAST(min(time) AS DATE) AS String), CAST(CAST(max(time) AS DATE) AS String) FROM stocks_intraday\n    UNION ALL\n    SELECT 'intraday quotes the source promised', sum(quotes), '', '' FROM stocks_intraday_symbols\n    UNION ALL\n    SELECT 'symbols with a history', count(*), '', '' FROM stocks_symbols\n    UNION ALL\n    SELECT 'market listings', count(*), '', '' FROM stocks_listings\n)\nORDER BY n_rows DESC",
    "files": "both_all",
    "expectRows": 5,
    "params": {}
  },
  {
    "id": "a1",
    "sql": "SELECT\n    symbol, count(*) AS n, floor(toFloat64(sum(toInt64(price*1000))) / (1000*count()) * 100 + 0.5) / 100 AS avg_price, max(high) AS max_high, sum(volume) AS total_vol\nFROM stocks_daily\nGROUP BY symbol\nORDER BY n DESC\nLIMIT 100",
    "files": "daily_all",
    "expectRows": 100,
    "params": {}
  },
  {
    "id": "a2",
    "sql": "SELECT\n    toYear(date) AS y, count(*) AS n, floor(toFloat64(sum(toInt64(price*1000))) / (1000*count()) * 100 + 0.5) / 100 AS avg_price\nFROM stocks_daily\nGROUP BY y\nORDER BY y",
    "files": "daily_all",
    "expectRows": 37,
    "params": {}
  },
  {
    "id": "a3",
    "sql": "SELECT\n    symbol, count(*) AS n, round(avg(price), 3) AS avg_price, max(price) AS max_price\nFROM stocks_intraday\nGROUP BY symbol\nORDER BY n DESC\nLIMIT 100",
    "files": "intraday_all",
    "expectRows": 100,
    "params": {}
  },
  {
    "id": "a4",
    "sql": "SELECT\n    count(*) AS n, sum(volume) AS total_vol\nFROM stocks_intraday\nWHERE price > 0.01",
    "files": "intraday_all",
    "expectRows": 1,
    "params": {}
  },
  {
    "id": "a5",
    "sql": "SELECT\n    avg(ask - bid) AS avg_spread\nFROM stocks_intraday\nWHERE ask > 0 AND bid > 0",
    "files": "intraday_all",
    "expectRows": 1,
    "params": {}
  },
  {
    "id": "j1",
    "sql": "SELECT i.symbol AS symbol, round(avg(i.price),3) AS avg_quote, round(avg(d.price),3) AS avg_daily, count(*) AS quotes FROM stocks_intraday i INNER JOIN stocks_daily d ON i.symbol = d.symbol GROUP BY i.symbol ORDER BY quotes DESC LIMIT 20",
    "files": "both_all",
    "expectRows": 20,
    "params": {}
  }
];
