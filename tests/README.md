# Offline test suite

Run `python -m unittest discover -s tests -v` from the repository root. The tests use fixtures and fake providers; they do not make live search-engine requests. GitHub Actions checks Python 3.9 and 3.13, compiles the project and smoke-tests the local server.
