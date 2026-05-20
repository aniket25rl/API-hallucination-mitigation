import argparse
import json

import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import train_test_split, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder


FEATURE_COLS = [
    "freq_bucket",
    "service",
    "num_required_params",
    "num_optional_params",
]

TARGET_COL = "needs_c2"


def make_model():
    categorical_features = ["freq_bucket", "service"]
    numeric_features = ["num_required_params", "num_optional_params"]

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "cat",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore")),
                    ]
                ),
                categorical_features,
            ),
            (
                "num",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="median")),
                    ]
                ),
                numeric_features,
            ),
        ]
    )

    clf = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            (
                "model",
                RandomForestClassifier(
                    n_estimators=200,
                    max_depth=10,
                    min_samples_leaf=5,
                    class_weight="balanced",
                    random_state=42,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    return clf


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


def evaluate_routing(model, df_test: pd.DataFrame):
    X_test = df_test[FEATURE_COLS]
    preds = model.predict(X_test)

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

    return {
        "c0_pass_rate_test": c0_pass_rate,
        "c2_pass_rate_test": c2_pass_rate,
        "ml_router_pass_rate_test": routed_pass_rate,
        "augmentation_rate_test": augmentation_rate,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="Path to router dataset CSV")
    parser.add_argument("--out", required=True, help="Path to save results JSON")
    parser.add_argument(
        "--split",
        choices=["random", "group_api"],
        default="random",
        help="Train/test split strategy",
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

    clf = make_model()
    clf.fit(X_train, y_train)
    y_pred = clf.predict(X_test)

    report = classification_report(y_test, y_pred, output_dict=True)
    cm = confusion_matrix(y_test, y_pred).tolist()

    routing_metrics = evaluate_routing(clf, test_df)

    results = {
        "split_mode": args.split,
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
        "routing_metrics": routing_metrics,
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()