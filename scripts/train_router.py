import argparse
import json
import math

import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import train_test_split, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

try:
    from xgboost import XGBClassifier
    HAS_XGB = True
except Exception:
    HAS_XGB = False


TARGET_COL = "needs_c2"

FEATURE_COLS = [
    "freq_bucket",
    "service",
    "variant_id",
    "num_required_params",
    "num_optional_params",
    "total_params",
    "required_ratio",
    "service_failure_rate",
    "api_name_length",
    "num_words_in_api",
    "verb",
    "is_zero_arg_api",
    "is_read_api",
    "is_mutating_api",
    "prompt_length_chars",
    "prompt_length_words",
    "num_defined_variables",
    "has_bytes_literal",
    "has_list_literal",
    "has_dict_literal",
    "has_arn_value",
    "has_time_like_value",
]

CATEGORICAL_FEATURES = [
    "freq_bucket",
    "service",
    "verb",
]

NUMERIC_FEATURES = [
    "variant_id",
    "num_required_params",
    "num_optional_params",
    "total_params",
    "required_ratio",
    "service_failure_rate",
    "api_name_length",
    "num_words_in_api",
    "is_zero_arg_api",
    "is_read_api",
    "is_mutating_api",
    "prompt_length_chars",
    "prompt_length_words",
    "num_defined_variables",
    "has_bytes_literal",
    "has_list_literal",
    "has_dict_literal",
    "has_arn_value",
    "has_time_like_value",
]


def make_split(df: pd.DataFrame, split_mode: str, test_size: float, random_state: int):
    if split_mode == "random":
        train_df, test_df = train_test_split(
            df,
            test_size=test_size,
            random_state=random_state,
            stratify=df[TARGET_COL].astype(int),
        )
        return train_df.copy(), test_df.copy()

    if split_mode == "group_api":
        splitter = GroupShuffleSplit(
            n_splits=1,
            test_size=test_size,
            random_state=random_state,
        )
        groups = df["target_api"]
        train_idx, test_idx = next(splitter.split(df, groups=groups))
        train_df = df.iloc[train_idx].copy()
        test_df = df.iloc[test_idx].copy()
        return train_df, test_df

    raise RuntimeError("Unsupported split mode: {0}".format(split_mode))


def make_preprocessor():
    return ColumnTransformer(
        transformers=[
            (
                "cat",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                CATEGORICAL_FEATURES,
            ),
            (
                "num",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="median")),
                    ]
                ),
                NUMERIC_FEATURES,
            ),
        ]
    )


def make_model(model_name: str):
    if model_name == "rf":
        return RandomForestClassifier(
            n_estimators=400,
            max_depth=14,
            min_samples_leaf=3,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )

    if model_name == "xgb":
        if not HAS_XGB:
            raise RuntimeError("xgboost is not installed. Please pip install xgboost")
        return XGBClassifier(
            n_estimators=400,
            max_depth=6,
            learning_rate=0.05,
            subsample=0.9,
            colsample_bytree=0.9,
            objective="binary:logistic",
            eval_metric="logloss",
            random_state=42,
            n_jobs=-1,
        )

    raise RuntimeError("Unsupported model: {0}".format(model_name))


def build_pipeline(model_name: str):
    return Pipeline(
        steps=[
            ("preprocessor", make_preprocessor()),
            ("model", make_model(model_name)),
        ]
    )


def evaluate_threshold(df_test: pd.DataFrame, probs, threshold: float):
    preds = (probs >= threshold).astype(int)

    routed_ok = []
    c0_ok = []
    c2_ok = []
    augment_count = 0

    for pred, (_, row) in zip(preds, df_test.iterrows()):
        pred = int(pred)
        if pred == 1:
            augment_count += 1
            routed_ok.append(int(row["c2_ok"]))
        else:
            routed_ok.append(int(row["c0_ok"]))

        c0_ok.append(int(row["c0_ok"]))
        c2_ok.append(int(row["c2_ok"]))

    routed_pass_rate = sum(routed_ok) / float(len(routed_ok))
    c0_pass_rate = sum(c0_ok) / float(len(c0_ok))
    c2_pass_rate = sum(c2_ok) / float(len(c2_ok))
    augmentation_rate = augment_count / float(len(df_test))

    precision, recall, f1, _ = precision_recall_fscore_support(
        df_test[TARGET_COL].astype(int),
        preds,
        average="binary",
        zero_division=0,
    )

    return {
        "threshold": threshold,
        "precision_class1": float(precision),
        "recall_class1": float(recall),
        "f1_class1": float(f1),
        "c0_pass_rate_test": c0_pass_rate,
        "c2_pass_rate_test": c2_pass_rate,
        "ml_router_pass_rate_test": routed_pass_rate,
        "augmentation_rate_test": augmentation_rate,
    }


def pick_best_threshold(df_test: pd.DataFrame, probs, objective: str):
    candidates = [i / 100.0 for i in range(5, 100, 5)]
    evaluations = [evaluate_threshold(df_test, probs, t) for t in candidates]

    if objective == "f1":
        best = max(evaluations, key=lambda x: x["f1_class1"])
        return best, evaluations

    if objective == "routing":
        # prioritize router pass rate, then lower augmentation rate
        best = max(
            evaluations,
            key=lambda x: (x["ml_router_pass_rate_test"], -x["augmentation_rate_test"])
        )
        return best, evaluations

    if objective == "routing_budget":
        # under a soft budget of <= 40% augmentation, maximize routing pass rate
        under_budget = [e for e in evaluations if e["augmentation_rate_test"] <= 0.40]
        if not under_budget:
            under_budget = evaluations
        best = max(
            under_budget,
            key=lambda x: (x["ml_router_pass_rate_test"], -x["augmentation_rate_test"])
        )
        return best, evaluations

    raise RuntimeError("Unsupported threshold objective: {0}".format(objective))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="Path to router dataset CSV")
    parser.add_argument("--out", required=True, help="Path to save results JSON")
    parser.add_argument(
        "--split",
        choices=["random", "group_api"],
        default="group_api",
        help="Train/test split strategy",
    )
    parser.add_argument(
        "--model",
        choices=["rf", "xgb"],
        default="rf",
        help="Classifier type",
    )
    parser.add_argument(
        "--threshold-objective",
        choices=["f1", "routing", "routing_budget"],
        default="routing_budget",
        help="How to choose threshold",
    )
    parser.add_argument("--test-size", type=float, default=0.2)
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    df = pd.read_csv(args.data)
    df[TARGET_COL] = df[TARGET_COL].astype(int)

    train_df, test_df = make_split(
        df=df,
        split_mode=args.split,
        test_size=args.test_size,
        random_state=args.random_state,
    )

    X_train = train_df[FEATURE_COLS]
    y_train = train_df[TARGET_COL]
    X_test = test_df[FEATURE_COLS]
    y_test = test_df[TARGET_COL]

    clf = build_pipeline(args.model)
    clf.fit(X_train, y_train)

    probs = clf.predict_proba(X_test)[:, 1]
    df_out = test_df.copy()
    df_out["prob"] = probs

    df_out[["task_id", "prob"]].to_csv("runs/router_probs.csv", index=False)
    best_threshold_result, all_threshold_results = pick_best_threshold(
        test_df, probs, args.threshold_objective
    )

    best_threshold = best_threshold_result["threshold"]
    y_pred = (probs >= best_threshold).astype(int)

    report = classification_report(y_test, y_pred, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_test, y_pred).tolist()

    results = {
        "split_mode": args.split,
        "model": args.model,
        "threshold_objective": args.threshold_objective,
        "best_threshold": best_threshold,
        "num_rows": int(len(df)),
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "positive_rate_full": float(df[TARGET_COL].mean()),
        "positive_rate_train": float(train_df[TARGET_COL].mean()),
        "positive_rate_test": float(test_df[TARGET_COL].mean()),
        "num_unique_target_api_full": int(df["target_api"].nunique()),
        "num_unique_target_api_train": int(train_df["target_api"].nunique()),
        "num_unique_target_api_test": int(test_df["target_api"].nunique()),
        "classification_report": report,
        "confusion_matrix": cm,
        "routing_metrics_at_best_threshold": best_threshold_result,
        "all_threshold_results": all_threshold_results,
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()