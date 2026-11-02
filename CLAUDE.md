# Agilize Project Guidelines

## Build & Test Commands
```bash
# Setup environment
python -m venv .venv
pip install -r requirements-dev.txt
pre-commit install

# Run all tests
pytest

# Run single test
pytest tests/test_file.py::test_function_name
pytest tests/test_file.py::TestClass::test_method

# Code quality
pre-commit run --all-files
```

## Code Style Guidelines
- **Imports**: Standard lib → Third-party → Project-specific with blank lines between groups
- **Types**: Use type annotations for class attributes; use Optional for nullable types
- **Naming**: snake_case for functions/variables, PascalCase for classes, UPPER_CASE for constants
- **Formatting**: 4-space indentation, max line length 99 characters
- **Error handling**: Use dictionary.get() with defaults, conditional checks before accessing data
- **Design patterns**: Use attrs library with @define decorators, factory methods (from_data)
- **Testing**: Use pytest fixtures, pytest-mock for mocking, responses for HTTP mocks
- **PRs**: Target the `develop` branch, not master