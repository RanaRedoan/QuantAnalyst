"""A small made-up household survey, so new users can try every feature straight away."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import Dataset


def sample_dataset(n: int = 600, seed: int = 7) -> Dataset:
    rng = np.random.default_rng(seed)
    district = rng.choice([1, 2, 3, 4], n, p=[0.34, 0.26, 0.2, 0.2])
    area = np.where(rng.random(n) < np.select([district == 1, district == 2], [0.7, 0.5], 0.3), 1, 2)
    sex = rng.choice([1, 2], n)
    age = np.clip(rng.normal(37, 12, n).round(), 18, 75).astype(int)
    edu_p = np.where(area == 1, 0.55, 0.3)
    high = rng.random(n) < edu_p
    education = np.where(high, rng.choice([0, 1, 2, 3, 4], n, p=[.08, .17, .3, .3, .15]),
                         rng.choice([0, 1, 2, 3, 4], n, p=[.25, .3, .28, .12, .05]))
    income = np.round(np.exp(rng.normal(9.6 + 0.35 * (area == 1) + 0.12 * education, 0.45, n)), -2)
    hh_size = np.clip(rng.poisson(4.4, n), 1, 12)
    phone_p = 0.55 + 0.2 * (area == 1) + 0.05 * education - 0.1 * (sex == 2)
    owns_phone = (rng.random(n) < np.clip(phone_p, 0.05, 0.98)).astype(int)
    sat_base = 2.6 + 0.3 * (area == 1) + 0.15 * education
    satisfaction = np.clip(np.round(rng.normal(sat_base, 0.9)), 1, 5).astype(int)
    sources = {}
    for i, (label, base) in enumerate([("Television", .7), ("Radio", .15), ("Newspaper", .3),
                                       ("Facebook or YouTube", .55), ("Friends and neighbours", .45)],
                                      start=1):
        p = base + (0.15 if label == "Facebook or YouTube" else 0) * (area == 1) - 0.05 * (sex == 2)
        sources[f"news_{i}"] = (rng.random(n) < np.clip(p, 0.02, 0.95)).astype(int)
    news = np.array([" ".join(str(i) for i in range(1, 6) if sources[f"news_{i}"][r]) for r in range(n)],
                    dtype=object)
    news[news == ""] = None
    weight = np.round(np.where(area == 1, 0.85, 1.2) * rng.uniform(0.8, 1.2, n), 3)
    income = income.astype(float)
    income[rng.random(n) < 0.04] = np.nan  # some people didn't say
    satisfaction = satisfaction.astype(float)
    satisfaction[rng.random(n) < 0.02] = np.nan

    df = pd.DataFrame({
        "hhid": np.arange(1001, 1001 + n),
        "district": district, "area": area, "sex": sex, "age": age, "education": education,
        "hh_size": hh_size, "income": income, "owns_phone": owns_phone,
        "satisfaction": satisfaction, "news": news, **sources, "weight": weight,
    })
    variable_labels = {
        "hhid": "Household ID",
        "district": "District",
        "area": "Area of residence",
        "sex": "Sex of respondent",
        "age": "Age of respondent (years)",
        "education": "Highest education completed",
        "hh_size": "Household size",
        "income": "Monthly household income (BDT)",
        "owns_phone": "Owns a smartphone",
        "satisfaction": "Satisfaction with local services",
        "weight": "Sampling weight",
        "news": "Where do you get news?",
        "news_1": "Television", "news_2": "Radio", "news_3": "Newspaper",
        "news_4": "Facebook or YouTube", "news_5": "Friends and neighbours",
    }
    value_labels = {
        "district": {1: "Dhaka", 2: "Chattogram", 3: "Khulna", 4: "Rajshahi"},
        "area": {1: "Urban", 2: "Rural"},
        "sex": {1: "Male", 2: "Female"},
        "education": {0: "No schooling", 1: "Primary", 2: "Secondary", 3: "Higher secondary",
                      4: "Graduate or above"},
        "owns_phone": {0: "No", 1: "Yes"},
        **{f"news_{i}": {0: "Not selected", 1: "Selected"} for i in range(1, 6)},
        "satisfaction": {1: "Very dissatisfied", 2: "Dissatisfied", 3: "Neutral", 4: "Satisfied",
                         5: "Very satisfied"},
    }
    ds = Dataset(df, "Sample household survey", "", variable_labels, value_labels,
                 file_label="Made-up data for trying QuantAnalyst")
    ds.variables["hhid"].kind = "text"
    ds.variables["hh_size"].kind = "numeric"
    return ds
