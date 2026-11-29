# ChronoSeek

**A lightweight, multi-source search engine built around local intelligence and verifiable sources.**

ChronoSeek is a Chrono project exploring a better way to search: gather results from multiple search providers, evaluate them locally, remove noise and duplication, and send people to the original source pages.

> **Project status: Early development.** This repository is the home for the ChronoSeek project. The interface below is an animated design preview, not a screenshot of a finished or currently working application. Features described as planned are not yet claims of implementation.

## Interface preview

<p align="center">
  <img src="assets/chronoseek-preview.svg" alt="Animated concept preview of the ChronoSeek search interface" width="100%" />
</p>

<p align="center"><sub>Animated concept · illustrative results and provider indicators · not live search data</sub></p>

## What ChronoSeek is aiming to do

- **Search across sources:** use Google as the primary provider where accessible, with other supported providers such as Bing, DuckDuckGo and Brave as alternatives or additional sources.
- **Keep query intelligence local:** handle query understanding, result cleanup, ranking, deduplication and relevance checks on the user's device.
- **Prioritise original sources:** show genuine destination pages and make it clear where each result came from.
- **Reduce noise:** filter weak, duplicate or unrelated results instead of filling the page with low-quality matches.
- **Stay lightweight:** target Python's standard library first, with the constraints of non-rooted Android/Termux and modest hardware in mind.

Provider availability and page formats can change. ChronoSeek will need to detect failures and degrade gracefully rather than pretend every provider is always available.

## Planned search flow

```text
User query
    |
    v
Local query understanding
    |
    v
Provider selection and retrieval
    |
    v
Result parsing and normalisation
    |
    v
Local deduplication and relevance checks
    |
    v
Local ranking
    |
    v
Source-linked results
```

The intended separation is deliberate:

| Component | Responsibility |
|---|---|
| Provider adapters | Retrieve search pages or results where supported |
| Query processing | Understand and prepare the search query locally |
| Normalisation | Convert provider-specific results into one common structure |
| Deduplication | Detect repeated pages and equivalent results |
| Relevance and ranking | Score and order results locally |
| Interface | Present useful results with their original source links |

## Privacy and design principles

1. **No remote AI relevance service.** Search-result relevance checks and ranking are intended to run locally.
2. **No AI-written search results.** ChronoSeek should surface source pages, not fabricate citations or replace them with generated answers.
3. **No invented links.** A result must point to a real destination supplied or verified by its provider.
4. **Honest provider status.** Unsupported, blocked or unavailable providers must be reported as such.
5. **Small-footprint engineering.** Avoid unnecessary dependencies, background services and paid API requirements.

Search providers may still receive the query when ChronoSeek requests results from them. Local processing does not mean the query is hidden from the selected search provider.

## Platform direction

The initial engineering target is **Python on Android Termux**, with support for ordinary Linux environments as practical. The project favours:

- Python standard library wherever reasonable
- No root requirement
- Low memory and storage usage
- Minimal network traffic
- Clear errors and useful diagnostics

## Current development status

This repository has just been established. The animated preview is a visual direction for the interface; it does not indicate that the search pipeline or provider integrations are complete.

Implementation milestones:

- [ ] Establish the lightweight project structure
- [ ] Build and test provider adapters independently
- [ ] Define a common result format
- [ ] Implement local normalisation and deduplication
- [ ] Implement local relevance scoring and ranking
- [ ] Build the search interface around real provider results
- [ ] Test on non-rooted Android/Termux
- [ ] Document verified setup and usage instructions

A milestone should only be marked complete when its behaviour has been implemented and tested.

## Repository structure

The repository will grow around independently testable components. The current `assets/` directory contains the README's animated concept preview.

## Name

**ChronoSeek** — part of the Chrono project family by **Chronodisrup**.

---

*Built with a source-first mindset: find the information, verify where it came from, and let the original source speak.*
