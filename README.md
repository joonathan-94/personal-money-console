# Personal Money Console

**Personal Money Console** is a privacy-focused desktop application for managing personal finances, inspired by the Japanese Kakeibo method. It is designed to run locally, keep financial information under the user's control, and remain useful without an Internet connection.

> **Project status:** Planning / initial development  
> **Target platform:** Windows desktop (initial target)  
> **Primary language:** Python  
> **Database:** Local PostgreSQL instance

---

## 1. Project vision

Build a practical personal finance workspace that helps users record, organize, review, and understand their money habits. The application will combine everyday financial management tools with the reflective approach of Kakeibo: not only tracking how much money is spent, but also encouraging conscious decisions about spending and saving.

The project is intended as a personal software-development and portfolio project. Its initial scope is local desktop use; commercial distribution is not part of the current plan.

## 2. Guiding principles

- **Privacy first:** financial information stays in the user's local environment.
- **Offline-first:** core features must work without an Internet connection.
- **User control:** transactions and financial records are entered and managed explicitly by the user.
- **Accuracy:** financial calculations must use decimal arithmetic rather than binary floating-point arithmetic.
- **Maintainability:** use clear architectural boundaries, automated tests, migrations, and technical documentation.
- **Incremental development:** implement and validate the product in small, reviewable phases.

## 3. Scope and main features

The following modules describe the intended product scope. They are a roadmap, not a claim that these features have already been implemented.

### 3.1 Dashboard

- Monthly overview of income, expenses, and savings.
- Summary of budgets and savings goals.
- Basic indicators and trends for the selected period.

### 3.2 Income and expense records

- Manually register income and expenses.
- Store date, amount, currency, category, description, and relevant notes.
- Edit, delete, search, filter, and review records.

### 3.3 Categories and Kakeibo method

Use the four traditional Kakeibo spending groups as the initial classification model:

- **Survival:** essential needs and everyday necessities.
- **Optional:** non-essential purchases and discretionary spending.
- **Culture:** learning, books, events, and cultural activities.
- **Extra:** unexpected, occasional, or exceptional expenses.

Categories should be configurable while preserving the relationship with the four initial groups. The exact category model will be documented during database design.

### 3.4 Budgets

- Define monthly budgets.
- Set spending limits by category or group.
- Compare planned amounts with actual spending.

### 3.5 Savings and financial goals

- Create savings goals with target amounts and dates.
- Record contributions and withdrawals where appropriate.
- Track progress toward each goal.

### 3.6 Reports and analysis

- Review income and expenses over time.
- Compare months and categories.
- Visualize trends and spending distribution.
- Export selected information for personal analysis and backup.

### 3.7 Kakeibo monthly reflection

Provide a monthly review to help the user reflect on questions such as:

- How much money was available?
- How much was spent and saved?
- Which expenses were necessary or avoidable?
- What went well, and what could be improved next month?

### 3.8 Financial tools: CLP, USD, and UF

An optional module will support currency and unit-of-account calculations involving:

- Chilean peso (CLP).
- United States dollar (USD).
- Chilean Unidad de Fomento (UF).

The module may provide conversions, historical reference values, and simple financial simulations. It must not become a dependency for the core application.

Exchange-value handling principles:

- Refreshing external values is voluntary and initiated by the user; no background polling.
- Values used by the application are stored locally.
- Each imported value should retain its source, effective date, and retrieval date.
- Users may enter values manually when they prefer not to connect to an external source.
- Historical calculations must retain the rate or reference value used at the time of calculation.
- A reliable Chilean source will be selected and documented before implementing online updates.

---

## 4. Privacy and connectivity

The application is designed to avoid unnecessary external dependencies.

**Out of scope for the initial project:**

- Cloud accounts or cloud synchronization.
- External authentication providers.
- Direct bank-account connections or automatic bank transactions.
- Advertising, analytics, or telemetry.
- Mandatory online services.
- Automatic background retrieval of exchange rates.

Internet access may be used by the optional exchange-value module only after an explicit user action. The main finance-management workflow must continue to work offline.

Local operation does not remove the need to protect the computer, PostgreSQL credentials, and backups. Backup and restore procedures will be designed and documented as part of the project.

## 5. Proposed technology stack

| Area | Technology | Purpose |
|---|---|---|
| Language | Python | Application logic and domain rules |
| Desktop UI | PySide6 + Qt Widgets | Native desktop interface |
| Database | PostgreSQL (local) | Persistent financial data |
| ORM | SQLAlchemy 2.x | Database mapping and queries |
| PostgreSQL driver | Psycopg 3 | Database connectivity |
| Migrations | Alembic | Versioned database schema changes |
| Charts | Matplotlib | Reports and financial visualizations |
| Testing | Pytest | Automated tests |
| Code quality | Ruff | Linting and formatting |
| Packaging | PyInstaller or `pyside6-deploy` | Windows executable / distribution |

The application will initially connect directly to the local database through its infrastructure layer. **FastAPI, a web frontend, Docker, AWS, and external deployment are not part of the initial architecture.**

### Financial precision

- Use Python `Decimal` for monetary calculations.
- Use PostgreSQL `NUMERIC` for stored monetary values and rates.
- Avoid Python `float` for financial arithmetic.
- Define currency and rounding rules explicitly during domain and database design.

---

## 6. Architecture direction

The codebase will follow a layered structure that separates the interface, use cases, business rules, and technical infrastructure.

- **Presentation:** PySide6 windows, dialogs, and reusable widgets.
- **Application:** use cases and application services that coordinate workflows.
- **Domain:** financial entities, value objects, and business rules.
- **Infrastructure:** PostgreSQL connection, SQLAlchemy mappings, repositories, and external exchange-value adapters.

The goal is to keep financial rules testable without requiring the desktop interface or a live database in every test.

### Initial project structure

```text
personal-money-console/
├── alembic/                  # Database migrations
├── docs/                     # Product and technical documentation
├── src/
│   └── money_console/
│       ├── main.py
│       ├── presentation/
│       │   ├── windows/
│       │   ├── dialogs/
│       │   └── widgets/
│       ├── application/
│       │   ├── services/
│       │   └── use_cases/
│       ├── domain/
│       │   ├── entities/
│       │   ├── value_objects/
│       │   └── rules/
│       ├── infrastructure/
│       │   ├── database/
│       │   ├── repositories/
│       │   └── exchange_rates/
│       └── resources/
├── tests/
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

This is the proposed initial structure. It may be adjusted when implementation details and module boundaries are validated.

---

## 7. Development roadmap

### Phase 0 — Product and technical definition

- Confirm product name, purpose, principles, and initial scope.
- Define functional and non-functional requirements.
- Document the Kakeibo classification model.
- Design the initial architecture and database model.
- Record important technical decisions (ADRs).

### Phase 1 — Repository and project foundation

- Create the GitHub repository and local project directory.
- Add the initial README, `.gitignore`, and `pyproject.toml`.
- Establish the `src/` layout and package skeleton.
- Define the development workflow and commit conventions.

### Phase 2 — Development environment and persistence

- Create and configure the Python virtual environment.
- Install and configure the initial dependencies.
- Establish a local PostgreSQL connection.
- Configure SQLAlchemy and Alembic.
- Add initial tests and validate database migrations.

### Phase 3 — Core finance MVP

- Implement the domain model and application use cases.
- Implement income and expense records.
- Implement Kakeibo groups and configurable categories.
- Add the first desktop screens and connect them to the application layer.

### Phase 4 — Budgets, goals, and monthly review

- Implement monthly budgets and category limits.
- Implement savings goals and progress tracking.
- Add the Kakeibo monthly reflection workflow.
- Add a useful dashboard based on persisted data.

### Phase 5 — Reports and financial analysis

- Add date and category filters.
- Add monthly and period comparisons.
- Add charts and export capabilities.

### Phase 6 — CLP, USD, and UF tools

- Define conversion and historical-value rules.
- Add manual value entry.
- Select and document a reliable source for optional updates.
- Store source information, effective dates, and retrieval dates.
- Add conversions and financial simulations.

### Phase 7 — Quality and Windows distribution

- Expand automated tests and validation.
- Review privacy, error handling, and data integrity.
- Implement backup and restore workflows.
- Refine usability and accessibility.
- Package and test a Windows executable and document installation and use.

Phases may overlap where useful, but each milestone should be reviewed and tested before moving on.

---

## 8. Documentation plan

The `docs/` directory will gradually contain:

- `PRODUCT_VISION.md` — product vision, audience, and principles.
- `REQUIREMENTS.md` — functional and non-functional requirements.
- `KAKEIBO_METHODOLOGY.md` — Kakeibo concepts and category rules.
- `ARCHITECTURE.md` — architecture and module boundaries.
- `DATABASE_DESIGN.md` — entities, relationships, and data constraints.
- `PRIVACY_SECURITY.md` — local data handling, credentials, and backups.
- `EXCHANGE_RATES.md` — CLP, USD, and UF value sources and calculation rules.
- `ROADMAP.md` — milestones and progress.
- `decisions/` — Architecture Decision Records (ADRs).

Documentation will be written primarily in Spanish. Code identifiers, package names, Git branches, and commit messages will use English where practical.

---

## 9. Development workflow

The project will be developed incrementally:

1. Work on a focused task or feature branch.
2. Review the design and implementation before merging.
3. Run automated tests and code-quality checks.
4. Update documentation when behavior or architecture changes.
5. Commit with a clear English message.
6. Push the branch and merge only after review.

Suggested commit prefixes include `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, and `chore:`.

---

## 10. Project status and decisions still to make

The following decisions remain open and should be settled during the relevant phase:

- Exact supported Python and PostgreSQL versions.
- Detailed database schema and currency/rounding rules.
- Final UI style and navigation structure.
- Exchange-value source and update strategy.
- Backup format and restore procedure.
- Packaging approach for Windows.
- Project license, before any public reuse or redistribution is invited.

The project name **Personal Money Console** is the selected working name for this personal project. Public search did not reveal an obvious exact-name software or app match, but trademark availability has not been legally certified. A formal search in the relevant national registries is required before any commercial use or trademark application.

---

## 11. Current status

**Current milestone:** Phase 0 — Product and technical definition.  
**Next step:** Create the repository, review this README, and then establish the initial documentation and project skeleton.
