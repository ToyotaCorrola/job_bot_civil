from dustpan.models import Company
from dustpan.scraping import load_company_data


def test_load_company_data(tmp_path):
    csv_path = tmp_path / "companies.csv"
    csv_path.write_text(
        "Name,Link,ClassName\n"
        "Acme Engineers,https://job-boards.greenhouse.io/acme,@greenhouse->FILTER:intern\n",
        encoding="utf-8",
    )
    companies = load_company_data(csv_path)
    assert companies, "No companies loaded"
    assert isinstance(companies[0], Company)
    first = companies[0]
    assert first.name and first.link and first.selector


def test_repo_companies_csv_loads():
    """The repo's own companies.csv parses, and every row is complete."""
    for company in load_company_data("companies.csv"):
        assert company.name and company.link and company.selector
