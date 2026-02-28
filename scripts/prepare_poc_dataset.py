#!/usr/bin/env python3
"""Build a small AML POC dataset from IBM HI-Large files.

Outputs:
- data/poc_transactions.csv
- data/poc_kyc.csv
"""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


@dataclass
class AccountStats:
    total: int = 0
    laundering: int = 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract ~10 customers and build enhanced KYC")
    parser.add_argument("--trans", default="data/HI-Large_Trans.csv", help="path to transaction csv")
    parser.add_argument("--patterns", default="data/HI-Large_Patterns.txt", help="path to patterns txt")
    parser.add_argument("--accounts", default="data/HI-Large_accounts.csv", help="path to accounts csv")
    parser.add_argument("--output-trans", default="data/poc_transactions.csv", help="output transactions csv")
    parser.add_argument("--output-kyc", default="data/poc_kyc.csv", help="output kyc csv")
    parser.add_argument("--customers", type=int, default=10, help="target customer count")
    parser.add_argument("--risk-ratio", type=float, default=0.4, help="share of risk customers")
    parser.add_argument("--min-txns", type=int, default=30, help="min txns to be eligible")
    parser.add_argument("--max-rows-per-customer", type=int, default=300, help="max exported rows per customer")
    parser.add_argument("--max-scan-rows", type=int, default=0, help="0 means scan full file")
    parser.add_argument("--max-export-scan-rows", type=int, default=0, help="0 means scan full file when exporting")
    parser.add_argument("--seed", type=int, default=42, help="random seed")
    return parser.parse_args()


def load_suspicious_accounts(patterns_path: Path) -> set[str]:
    suspicious = set()
    with patterns_path.open("r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("BEGIN") or line.startswith("END"):
                continue
            cols = [c.strip() for c in line.split(",")]
            if len(cols) < 5:
                continue
            suspicious.add(cols[2])
            suspicious.add(cols[4])
    return suspicious


def scan_account_stats(trans_path: Path, max_scan_rows: int) -> dict[str, AccountStats]:
    stats: dict[str, AccountStats] = defaultdict(AccountStats)
    with trans_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        next(reader, None)
        for idx, row in enumerate(reader, start=1):
            if max_scan_rows and idx > max_scan_rows:
                break
            if len(row) < 11:
                continue
            from_acct = row[2].strip()
            to_acct = row[4].strip()
            is_laundering = row[10].strip() == "1"
            for acct in (from_acct, to_acct):
                s = stats[acct]
                s.total += 1
                if is_laundering:
                    s.laundering += 1
    return stats


def choose_customers(
    stats: dict[str, AccountStats], suspicious_accounts: set[str], n_customers: int, risk_ratio: float, min_txns: int, seed: int
) -> list[str]:
    rng = random.Random(seed)
    eligible = [acct for acct, s in stats.items() if s.total >= min_txns]
    if len(eligible) < n_customers:
        # Relax threshold when scan window is small.
        relaxed_threshold = max(1, min_txns // 3)
        eligible = [acct for acct, s in stats.items() if s.total >= relaxed_threshold]
    if len(eligible) < n_customers:
        eligible = list(stats.keys())

    risk_candidates = [acct for acct in eligible if acct in suspicious_accounts or stats[acct].laundering > 0]
    risk_candidates.sort(
        key=lambda a: (
            stats[a].laundering,
            (stats[a].laundering / stats[a].total) if stats[a].total else 0.0,
            stats[a].total,
        ),
        reverse=True,
    )

    risk_target = max(1, int(round(n_customers * risk_ratio)))
    chosen_risk = risk_candidates[:risk_target]

    normal_candidates = [acct for acct in eligible if acct not in set(chosen_risk)]
    normal_candidates = [acct for acct in normal_candidates if stats[acct].laundering == 0]
    rng.shuffle(normal_candidates)

    remaining = max(0, n_customers - len(chosen_risk))
    chosen_normal = normal_candidates[:remaining]

    selected = chosen_risk + chosen_normal
    if len(selected) < n_customers:
        backup = [acct for acct in eligible if acct not in set(selected)]
        rng.shuffle(backup)
        selected.extend(backup[: n_customers - len(selected)])

    return selected[:n_customers]


def load_account_meta(accounts_path: Path, selected: set[str]) -> dict[str, dict[str, str]]:
    meta: dict[str, dict[str, str]] = {}
    with accounts_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            acct = (row.get("Account Number") or "").strip()
            if acct in selected:
                meta[acct] = {
                    "bank_id": (row.get("Bank ID") or "").strip(),
                    "entity_name": (row.get("Entity Name") or "").strip(),
                }
    return meta


def classify_risk(stats: AccountStats) -> tuple[str, float]:
    ratio = (stats.laundering / stats.total) if stats.total else 0.0
    if stats.laundering >= 3 or ratio >= 0.1:
        return "high", ratio
    if stats.laundering >= 1 or ratio >= 0.03:
        return "medium", ratio
    return "low", ratio


def assign_profile(entity_name: str, risk_rating: str, rng: random.Random) -> tuple[str, int, str]:
    entity_type = (entity_name.split("#", 1)[0].strip() if entity_name else "Unknown")

    if entity_type == "Corporation":
        return "Business Owner", rng.randint(35, 62), entity_type
    if entity_type == "Partnership":
        return "Partner", rng.randint(30, 58), entity_type

    if risk_rating == "high":
        return rng.choice(["Trader", "Cash Business Operator", "Consultant"]), rng.randint(28, 55), entity_type
    return rng.choice(["Teacher", "Engineer", "Freelancer", "Student"]), rng.randint(20, 52), entity_type


def export_transactions(
    trans_path: Path, selected: set[str], output_path: Path, max_rows_per_customer: int, max_export_scan_rows: int
) -> None:
    written_per_customer: dict[str, int] = defaultdict(int)

    fieldnames = [
        "txn_id",
        "customer_id",
        "txn_dt",
        "amount",
        "counter_party",
        "txn_type",
        "direction",
        "is_laundering",
        "payment_format",
        "currency",
        "from_bank",
        "to_bank",
    ]

    with trans_path.open("r", encoding="utf-8", newline="") as src, output_path.open("w", encoding="utf-8", newline="") as dst:
        reader = csv.reader(src)
        next(reader, None)
        writer = csv.DictWriter(dst, fieldnames=fieldnames)
        writer.writeheader()

        for idx, row in enumerate(reader, start=1):
            if max_export_scan_rows and idx > max_export_scan_rows:
                break
            if len(row) < 11:
                continue

            ts, from_bank, from_acct, to_bank, to_acct = row[0].strip(), row[1].strip(), row[2].strip(), row[3].strip(), row[4].strip()
            amt_recv, curr_recv = row[5].strip(), row[6].strip()
            amt_paid, curr_paid = row[7].strip(), row[8].strip()
            pay_format, is_laundering = row[9].strip(), row[10].strip()

            if from_acct in selected and written_per_customer[from_acct] < max_rows_per_customer:
                writer.writerow(
                    {
                        "txn_id": f"T{idx}_OUT",
                        "customer_id": from_acct,
                        "txn_dt": ts,
                        "amount": amt_paid,
                        "counter_party": to_acct,
                        "txn_type": pay_format,
                        "direction": "out",
                        "is_laundering": is_laundering,
                        "payment_format": pay_format,
                        "currency": curr_paid,
                        "from_bank": from_bank,
                        "to_bank": to_bank,
                    }
                )
                written_per_customer[from_acct] += 1

            if to_acct in selected and written_per_customer[to_acct] < max_rows_per_customer:
                writer.writerow(
                    {
                        "txn_id": f"T{idx}_IN",
                        "customer_id": to_acct,
                        "txn_dt": ts,
                        "amount": amt_recv,
                        "counter_party": from_acct,
                        "txn_type": pay_format,
                        "direction": "in",
                        "is_laundering": is_laundering,
                        "payment_format": pay_format,
                        "currency": curr_recv,
                        "from_bank": from_bank,
                        "to_bank": to_bank,
                    }
                )
                written_per_customer[to_acct] += 1

            # Stop early when all selected customers reached target rows.
            if selected and all(written_per_customer[c] >= max_rows_per_customer for c in selected):
                break


def export_kyc(
    output_path: Path,
    selected: list[str],
    stats: dict[str, AccountStats],
    account_meta: dict[str, dict[str, str]],
    seed: int,
) -> None:
    rng = random.Random(seed)
    fieldnames = [
        "customer_id",
        "job",
        "age",
        "risk_rating",
        "entity_type",
        "entity_name",
        "bank_id",
        "total_txn_count",
        "laundering_txn_count",
        "laundering_ratio",
    ]

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for customer_id in selected:
            s = stats.get(customer_id, AccountStats())
            risk_rating, ratio = classify_risk(s)
            meta = account_meta.get(customer_id, {})
            entity_name = meta.get("entity_name", "")
            bank_id = meta.get("bank_id", "")
            job, age, entity_type = assign_profile(entity_name, risk_rating, rng)
            writer.writerow(
                {
                    "customer_id": customer_id,
                    "job": job,
                    "age": age,
                    "risk_rating": risk_rating,
                    "entity_type": entity_type,
                    "entity_name": entity_name,
                    "bank_id": bank_id,
                    "total_txn_count": s.total,
                    "laundering_txn_count": s.laundering,
                    "laundering_ratio": f"{ratio:.4f}",
                }
            )


def main() -> None:
    args = parse_args()

    trans_path = Path(args.trans)
    patterns_path = Path(args.patterns)
    accounts_path = Path(args.accounts)
    out_trans_path = Path(args.output_trans)
    out_kyc_path = Path(args.output_kyc)

    suspicious_accounts = load_suspicious_accounts(patterns_path)
    stats = scan_account_stats(trans_path, args.max_scan_rows)

    selected = choose_customers(
        stats=stats,
        suspicious_accounts=suspicious_accounts,
        n_customers=args.customers,
        risk_ratio=args.risk_ratio,
        min_txns=args.min_txns,
        seed=args.seed,
    )

    account_meta = load_account_meta(accounts_path, set(selected))
    export_transactions(
        trans_path,
        set(selected),
        out_trans_path,
        args.max_rows_per_customer,
        args.max_export_scan_rows,
    )
    export_kyc(out_kyc_path, selected, stats, account_meta, args.seed)

    print(f"Selected customers: {len(selected)}")
    print("Outputs:")
    print(f"- {out_trans_path}")
    print(f"- {out_kyc_path}")


if __name__ == "__main__":
    main()
