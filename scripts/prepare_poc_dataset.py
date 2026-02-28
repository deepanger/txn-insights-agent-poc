#!/usr/bin/env python3
"""Generate synthetic AML POC data for prompt validation.

This generator creates customers and transactions intentionally shaped for:
- risk_label=round_amount
- risk_label=structuring
- control baseline samples

Outputs:
- data/poc_transactions.csv
- data/poc_kyc.csv
- data/poc_truth.csv
- data/poc_eval_customers.csv
"""

from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path


TXN_FIELDS = [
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

KYC_FIELDS = [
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

TRUTH_FIELDS = [
    "customer_id",
    "profile_type",
    "true_round_amount",
    "true_structuring",
    "in_eval_cohort",
]

EVAL_CUSTOMERS_FIELDS = [
    "customer_id",
    "profile_type",
    "selected_order",
]


@dataclass
class CustomerSpec:
    customer_id: str
    profile_type: str
    bank_id: str
    entity_type: str
    entity_name: str
    job: str
    age: int
    risk_rating: str
    target_txn_count: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate synthetic AML POC dataset")
    parser.add_argument("--output-trans", default="data/poc_transactions.csv", help="output transactions csv")
    parser.add_argument("--output-kyc", default="data/poc_kyc.csv", help="output kyc csv")
    parser.add_argument("--output-truth", default="data/poc_truth.csv", help="output ground-truth csv")
    parser.add_argument("--output-eval-customers", default="data/poc_eval_customers.csv", help="output fixed eval-customer list")
    parser.add_argument("--customers", type=int, default=12, help="total customers")
    parser.add_argument("--round-customers", type=int, default=4, help="round_amount suspicious customers")
    parser.add_argument("--struct-customers", type=int, default=4, help="structuring suspicious customers")
    parser.add_argument("--months", type=int, default=4, help="history months to generate")
    parser.add_argument("--seed", type=int, default=42, help="random seed")
    return parser.parse_args()


def _month_start(base: datetime, offset: int) -> datetime:
    # base is first day of month; offset >= 0
    y = base.year
    m = base.month + offset
    while m > 12:
        y += 1
        m -= 12
    return datetime(y, m, 1, 0, 0)


def _fmt_dt(ts: datetime) -> str:
    return ts.strftime("%Y/%m/%d %H:%M")


def _pick_customer_ids(total: int) -> list[str]:
    fixed = ["100428A08", "100428660"]
    ids = fixed[:]
    i = 1
    while len(ids) < total:
        ids.append(f"CUST{i:06d}")
        i += 1
    return ids[:total]


def _build_customer_specs(args: argparse.Namespace, rng: random.Random) -> list[CustomerSpec]:
    if args.round_customers + args.struct_customers > args.customers:
        raise ValueError("round-customers + struct-customers cannot exceed customers")

    ids = _pick_customer_ids(args.customers)
    specs: list[CustomerSpec] = []
    for idx, cid in enumerate(ids):
        if idx < args.round_customers:
            ptype = "round_amount"
            risk = "high"
        elif idx < args.round_customers + args.struct_customers:
            ptype = "structuring"
            risk = "high"
        else:
            ptype = "control"
            risk = rng.choice(["low", "medium"])
        entity_type = rng.choice(["Individual", "Corporation", "Partnership"])
        # Guarantee high variance across customers:
        # first one tiny (~20-30), second one very large (~3000), others mixed.
        if idx == 0:
            target_txn = rng.randint(20, 30)
        elif idx == 1:
            target_txn = rng.randint(2600, 3000)
        else:
            roll = rng.random()
            if roll < 0.25:
                target_txn = rng.randint(20, 35)
            elif roll < 0.75:
                target_txn = rng.randint(120, 700)
            else:
                target_txn = rng.randint(1200, 3000)
        specs.append(
            CustomerSpec(
                customer_id=cid,
                profile_type=ptype,
                bank_id=f"{rng.randint(1, 999):03d}",
                entity_type=entity_type,
                entity_name=f"{entity_type} #{rng.randint(10000, 99999)}",
                job=rng.choice(["Analyst", "Trader", "Operator", "Manager", "Consultant", "Engineer"]),
                age=rng.randint(24, 61),
                risk_rating=risk,
                target_txn_count=target_txn,
            )
        )
    return specs


def _split_counts(total: int, buckets: int, rng: random.Random) -> list[int]:
    if buckets <= 0:
        return []
    weights = [rng.uniform(0.6, 1.6) for _ in range(buckets)]
    s = sum(weights)
    counts = [max(1, int(total * w / s)) for w in weights]
    diff = total - sum(counts)
    i = 0
    while diff != 0:
        j = i % buckets
        if diff > 0:
            counts[j] += 1
            diff -= 1
        elif counts[j] > 1:
            counts[j] -= 1
            diff += 1
        i += 1
    return counts


def _row(
    txn_id: str,
    customer_id: str,
    ts: datetime,
    amount: float,
    counter_party: str,
    txn_type: str,
    direction: str,
    is_laundering: int,
    from_bank: str,
    to_bank: str,
) -> dict[str, str]:
    amount_txt = f"{amount:.2f}"
    return {
        "txn_id": txn_id,
        "customer_id": customer_id,
        "txn_dt": _fmt_dt(ts),
        "amount": amount_txt,
        "counter_party": counter_party,
        "txn_type": txn_type,
        "direction": direction,
        "is_laundering": str(is_laundering),
        "payment_format": txn_type,
        "currency": "US Dollar",
        "from_bank": from_bank,
        "to_bank": to_bank,
    }


def _gen_round_amount_customer(
    spec: CustomerSpec,
    months: int,
    start_month: datetime,
    rng: random.Random,
    txn_seq: int,
) -> tuple[list[dict[str, str]], int]:
    rows: list[dict[str, str]] = []
    heavy_month = rng.randint(max(0, months - 2), months - 1)
    monthly_counts = _split_counts(spec.target_txn_count, months, rng)
    monthly_counts[heavy_month] = int(monthly_counts[heavy_month] * 1.35)
    rebalance = sum(monthly_counts) - spec.target_txn_count
    if rebalance > 0:
        for i in range(months):
            if i != heavy_month and rebalance > 0 and monthly_counts[i] > 1:
                cut = min(rebalance, max(1, int(monthly_counts[i] * 0.15)))
                monthly_counts[i] -= cut
                rebalance -= cut
    hot_cp = f"{spec.customer_id}_CP_HOT"
    for m in range(months):
        month_base = _month_start(start_month, m)
        base_n = max(1, monthly_counts[m])
        for i in range(base_n):
            day = rng.randint(1, 26)
            ts = month_base + timedelta(days=day - 1, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            if i < int(base_n * 0.7):
                amt = float(rng.choice([5000, 7500, 10000, 12000, 15000, 20000, 30000]))
                cp = hot_cp if rng.random() < 0.6 else f"{spec.customer_id}_CP_{rng.randint(1, 25):03d}"
                laundering = 1 if m == heavy_month and amt >= 10000 else 0
                direction = "out"
            else:
                amt = round(rng.uniform(320.15, 4500.89), 2)
                cp = f"{spec.customer_id}_CP_{rng.randint(26, 80):03d}"
                laundering = 0
                direction = rng.choice(["in", "out"])
            txn_seq += 1
            rows.append(
                _row(
                    txn_id=f"T{txn_seq}",
                    customer_id=spec.customer_id,
                    ts=ts,
                    amount=amt,
                    counter_party=cp,
                    txn_type=rng.choice(["Cash", "Cheque", "Credit Card", "Wire"]),
                    direction=direction,
                    is_laundering=laundering,
                    from_bank=spec.bank_id,
                    to_bank=f"{rng.randint(1, 999):03d}",
                )
            )
    return rows, txn_seq


def _gen_structuring_customer(
    spec: CustomerSpec,
    months: int,
    start_month: datetime,
    rng: random.Random,
    txn_seq: int,
) -> tuple[list[dict[str, str]], int]:
    rows: list[dict[str, str]] = []
    burst_month = rng.randint(max(0, months - 2), months - 1)
    monthly_counts = _split_counts(spec.target_txn_count, months, rng)
    for m in range(months):
        month_base = _month_start(start_month, m)
        burst_n = max(12, int(monthly_counts[m] * 0.35)) if m == burst_month else 0
        base_n = max(1, monthly_counts[m] - burst_n)
        # Background normal traffic.
        for _ in range(base_n):
            day = rng.randint(1, 26)
            ts = month_base + timedelta(days=day - 1, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            txn_seq += 1
            rows.append(
                _row(
                    txn_id=f"T{txn_seq}",
                    customer_id=spec.customer_id,
                    ts=ts,
                    amount=round(rng.uniform(1200.11, 22000.79), 2),
                    counter_party=f"{spec.customer_id}_CP_{rng.randint(1, 70):03d}",
                    txn_type=rng.choice(["Cheque", "Wire", "Credit Card"]),
                    direction=rng.choice(["out", "out", "in"]),
                    is_laundering=0,
                    from_bank=spec.bank_id,
                    to_bank=f"{rng.randint(1, 999):03d}",
                )
            )

        if m == burst_month:
            burst_groups = max(2, min(10, burst_n // 8))
            per_group = max(6, burst_n // burst_groups)
            for g in range(burst_groups):
                burst_day = min(26, 3 + g * 2 + rng.randint(0, 1))
                cp = f"{spec.customer_id}_STRUCT_CP_{rng.randint(1, 4):02d}"
                start_ts = month_base + timedelta(days=burst_day - 1, hours=9 + (g % 6), minutes=rng.randint(0, 20))
                for k in range(per_group):
                    ts = start_ts + timedelta(minutes=35 * k + rng.randint(0, 6))
                    amt = round(rng.uniform(8200, 9800), 2)  # below 10k cap
                    txn_seq += 1
                    rows.append(
                        _row(
                            txn_id=f"T{txn_seq}",
                            customer_id=spec.customer_id,
                            ts=ts,
                            amount=amt,
                            counter_party=cp,
                            txn_type=rng.choice(["Cash", "Cheque"]),
                            direction="out",
                            is_laundering=1,
                            from_bank=spec.bank_id,
                            to_bank=f"{rng.randint(1, 999):03d}",
                        )
                    )
    return rows, txn_seq


def _gen_control_customer(
    spec: CustomerSpec,
    months: int,
    start_month: datetime,
    rng: random.Random,
    txn_seq: int,
) -> tuple[list[dict[str, str]], int]:
    rows: list[dict[str, str]] = []
    monthly_counts = _split_counts(spec.target_txn_count, months, rng)
    for m in range(months):
        month_base = _month_start(start_month, m)
        for _ in range(max(1, monthly_counts[m])):
            day = rng.randint(1, 26)
            ts = month_base + timedelta(days=day - 1, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            # Avoid clear round/integer-heavy and avoid repeated burst behavior.
            amt = round(rng.uniform(110.37, 14500.83), 2)
            if float(int(amt)) == amt:
                amt += 0.41
            txn_seq += 1
            rows.append(
                _row(
                    txn_id=f"T{txn_seq}",
                    customer_id=spec.customer_id,
                    ts=ts,
                    amount=amt,
                    counter_party=f"{spec.customer_id}_CP_{rng.randint(1, 90):03d}",
                    txn_type=rng.choice(["Wire", "Cheque", "Credit Card"]),
                    direction=rng.choice(["in", "out"]),
                    is_laundering=0,
                    from_bank=spec.bank_id,
                    to_bank=f"{rng.randint(1, 999):03d}",
                )
            )
    return rows, txn_seq


def _to_kyc(specs: list[CustomerSpec], rows: list[dict[str, str]]) -> list[dict[str, str]]:
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "laundering": 0})
    for r in rows:
        cid = r["customer_id"]
        stats[cid]["total"] += 1
        stats[cid]["laundering"] += int(r["is_laundering"])

    kyc_rows: list[dict[str, str]] = []
    for s in specs:
        total = stats[s.customer_id]["total"]
        laundering = stats[s.customer_id]["laundering"]
        ratio = (laundering / total) if total else 0.0
        kyc_rows.append(
            {
                "customer_id": s.customer_id,
                "job": s.job,
                "age": str(s.age),
                "risk_rating": s.risk_rating,
                "entity_type": s.entity_type,
                "entity_name": s.entity_name,
                "bank_id": s.bank_id,
                "total_txn_count": str(total),
                "laundering_txn_count": str(laundering),
                "laundering_ratio": f"{ratio:.4f}",
            }
        )
    return kyc_rows


def _build_truth_rows(specs: list[CustomerSpec], eval_customer_ids: set[str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for s in specs:
        rows.append(
            {
                "customer_id": s.customer_id,
                "profile_type": s.profile_type,
                "true_round_amount": "1" if s.profile_type == "round_amount" else "0",
                "true_structuring": "1" if s.profile_type == "structuring" else "0",
                "in_eval_cohort": "1" if s.customer_id in eval_customer_ids else "0",
            }
        )
    return rows


def _build_eval_customers(specs: list[CustomerSpec], rng: random.Random) -> list[dict[str, str]]:
    by_type: dict[str, list[CustomerSpec]] = defaultdict(list)
    for s in specs:
        by_type[s.profile_type].append(s)

    for k in by_type:
        rng.shuffle(by_type[k])

    target = {
        "round_amount": 4,
        "structuring": 4,
        "control": 2,
    }
    chosen: list[CustomerSpec] = []
    for ptype in ["round_amount", "structuring", "control"]:
        need = target.get(ptype, 0)
        chosen.extend(by_type.get(ptype, [])[:need])

    if len(chosen) < 10:
        leftovers = [s for s in specs if s.customer_id not in {c.customer_id for c in chosen}]
        rng.shuffle(leftovers)
        chosen.extend(leftovers[: 10 - len(chosen)])

    if len(chosen) > 10:
        chosen = chosen[:10]

    rows: list[dict[str, str]] = []
    for i, s in enumerate(chosen, start=1):
        rows.append(
            {
                "customer_id": s.customer_id,
                "profile_type": s.profile_type,
                "selected_order": str(i),
            }
        )
    return rows


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def main() -> None:
    args = parse_args()
    rng = random.Random(args.seed)
    specs = _build_customer_specs(args, rng)
    eval_rows = _build_eval_customers(specs, rng)
    eval_ids = {r["customer_id"] for r in eval_rows}

    start_month = datetime(2022, 5, 1, 0, 0)
    txn_rows: list[dict[str, str]] = []
    txn_seq = 100000
    for spec in specs:
        if spec.profile_type == "round_amount":
            rows, txn_seq = _gen_round_amount_customer(spec, args.months, start_month, rng, txn_seq)
        elif spec.profile_type == "structuring":
            rows, txn_seq = _gen_structuring_customer(spec, args.months, start_month, rng, txn_seq)
        else:
            rows, txn_seq = _gen_control_customer(spec, args.months, start_month, rng, txn_seq)
        txn_rows.extend(rows)

    txn_rows.sort(key=lambda x: (x["customer_id"], x["txn_dt"], x["txn_id"]))
    kyc_rows = _to_kyc(specs, txn_rows)
    truth_rows = _build_truth_rows(specs, eval_ids)

    out_trans_path = Path(args.output_trans)
    out_kyc_path = Path(args.output_kyc)
    out_truth_path = Path(args.output_truth)
    out_eval_customers_path = Path(args.output_eval_customers)
    write_csv(out_trans_path, TXN_FIELDS, txn_rows)
    write_csv(out_kyc_path, KYC_FIELDS, kyc_rows)
    write_csv(out_truth_path, TRUTH_FIELDS, truth_rows)
    write_csv(out_eval_customers_path, EVAL_CUSTOMERS_FIELDS, eval_rows)

    print(f"customers={len(specs)}")
    print(f"round_amount_customers={args.round_customers}")
    print(f"structuring_customers={args.struct_customers}")
    print(f"control_customers={args.customers - args.round_customers - args.struct_customers}")
    print(f"transactions={len(txn_rows)}")
    by_customer: dict[str, int] = defaultdict(int)
    for row in txn_rows:
        by_customer[row["customer_id"]] += 1
    print(f"min_customer_txn={min(by_customer.values())}")
    print(f"max_customer_txn={max(by_customer.values())}")
    print("Outputs:")
    print(f"- {out_trans_path}")
    print(f"- {out_kyc_path}")
    print(f"- {out_truth_path}")
    print(f"- {out_eval_customers_path}")


if __name__ == "__main__":
    main()
