"""Shared fixtures providing a multi-language sample repository."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture()
def sample_repo(tmp_path: Path) -> Path:
    """Create a realistic multi-language repository inside a temporary directory."""
    (tmp_path / ".gitignore").write_text(
        "\n".join(
            [
                "# Build artifacts",
                "*.log",
                "!important.log",
                "dist/",
                "ignored_dir/",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (tmp_path / "app.log").write_text("secret_token = 'ignored_log'\n", encoding="utf-8")
    (tmp_path / "important.log").write_text("secret_token = 'kept_log'\n", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "bundle.js").write_text("function secret_token() {}\n", encoding="utf-8")
    (tmp_path / "ignored_dir").mkdir()
    (tmp_path / "ignored_dir" / "skip.py").write_text(
        "def should_skip():\n    pass\n", encoding="utf-8"
    )

    # Nested .gitignore
    pkg_dir = tmp_path / "src" / "pkg"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / ".gitignore").write_text("generated_*.py\n", encoding="utf-8")
    (pkg_dir / "generated_stub.py").write_text(
        "def generated_only():\n    return 1\n", encoding="utf-8"
    )

    (pkg_dir / "service.py").write_text(
        '''"""Core billing service module."""

from dataclasses import dataclass


@dataclass
class Invoice:
    """Represents a customer invoice."""

    invoice_id: str
    amount_cents: int

    @property
    def dollars(self) -> float:
        """Convert cents to dollars."""
        return self.amount_cents / 100.0

    async def send_receipt(self, email: str) -> bool:
        """Deliver a receipt asynchronously."""
        token = compute_total(self.amount_cents)
        return bool(email and token >= 0)


def compute_total(subtotal: int, tax_bps: int = 0) -> int:
    """Compute final total in cents."""
    tax = (subtotal * tax_bps) // 10_000
    return subtotal + tax


def compute_total_legacy(subtotal: int) -> int:
    return subtotal
''',
        encoding="utf-8",
    )

    (pkg_dir / "consumer.py").write_text(
        """from pkg.service import Invoice, compute_total
from pkg.service import compute_total_legacy


def run_billing() -> int:
    inv = Invoice("inv_1", 2500)
    total = compute_total(inv.amount_cents, tax_bps=825)
    _legacy = compute_total_legacy(inv.amount_cents)
    return total + (_legacy * 0)
""",
        encoding="utf-8",
    )

    # TypeScript file
    web_dir = tmp_path / "web"
    web_dir.mkdir()
    (web_dir / "client.ts").write_text(
        """/** Configuration options for the API client. */
export interface ClientConfig {
  baseUrl: string;
  timeoutMs: number;
}

export type RequestId = string;

export enum HttpStatus {
  Ok = 200,
  NotFound = 404,
}

/** HTTP client for billing endpoints. */
export class BillingClient {
  private readonly cfg: ClientConfig;

  constructor(cfg: ClientConfig) {
    this.cfg = cfg;
  }

  /** Fetch invoice summary by ID. */
  async fetchInvoice(id: RequestId): Promise<number> {
    if (!id) {
      return 0;
    }
    return this.cfg.timeoutMs;
  }
}

/** Format cents as USD text. */
export const formatUsd = (cents: number): string => {
  return `$${(cents / 100).toFixed(2)}`;
};
""",
        encoding="utf-8",
    )

    # Go file
    go_dir = tmp_path / "cmd"
    go_dir.mkdir()
    (go_dir / "worker.go").write_text(
        """package cmd

// Worker processes queued jobs.
type Worker struct {
\tConcurrency int
}

// Runner defines the execution contract.
type Runner interface {
\tRun() error
}

// Start launches the worker loop.
func (w *Worker) Start(limit int) error {
\tif limit <= 0 {
\t\treturn nil
\t}
\treturn nil
}

// NewWorker constructs a Worker with default concurrency.
func NewWorker() *Worker {
\treturn &Worker{Concurrency: 4}
}
""",
        encoding="utf-8",
    )

    # Rust file
    rs_dir = tmp_path / "crates"
    rs_dir.mkdir()
    (rs_dir / "engine.rs").write_text(
        """/// Stores search index state.
pub struct Indexer {
    pub capacity: usize,
}

/// Supported ranking modes.
pub enum RankMode {
    Exact,
    Fuzzy,
}

/// Trait for scoring documents.
pub trait Scorer {
    fn score(&self, query: &str) -> f64;
}

impl Indexer {
    /// Create a new Indexer with the given capacity.
    pub fn new(capacity: usize) -> Self {
        Self { capacity }
    }

    pub async fn refresh(&mut self) -> usize {
        self.capacity
    }
}

/// Top-level helper function.
pub fn normalize_term(term: &str) -> String {
    term.trim().to_lowercase()
}
""",
        encoding="utf-8",
    )

    # Binary file
    (tmp_path / "logo.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x01")

    # Markdown doc
    (tmp_path / "NOTES.md").write_text(
        "# Architecture\n\nOverview text.\n\n## Indexing\n\nDetails here.\n",
        encoding="utf-8",
    )

    return tmp_path
