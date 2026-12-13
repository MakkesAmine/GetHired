"""Tools that the European skills list (ESCO) does not have, with the names people write.

`NAMES` are matched whatever the capitals. `CAPITALISED` names are also ordinary words
("excel", "react"), so they only count when written with their capital letter.
"""

import re

NAMES = {
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services"],
    "Microsoft Azure": ["microsoft azure", "azure"],
    "Google Cloud": ["google cloud platform", "google cloud", "gcp"],
    "Terraform": ["terraform"],
    "Ansible": ["ansible"],
    "Jenkins": ["jenkins"],
    "GitHub Actions": ["github actions"],
    "GitLab CI": ["gitlab ci"],
    "Git": ["git"],
    "Linux": ["linux"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau software"],
    "React": ["react.js", "reactjs"],
    "Angular": ["angular", "angularjs"],
    "Vue.js": ["vue.js", "vuejs"],
    "Node.js": ["node.js", "nodejs"],
    "Next.js": ["next.js", "nextjs"],
    "Spring Boot": ["spring boot", "springboot"],
    "Django": ["django"],
    "Flask": [],
    "FastAPI": ["fastapi"],
    "TypeScript": ["typescript"],
    "GraphQL": ["graphql"],
    "REST APIs": ["rest apis", "rest api", "api rest"],
    "TensorFlow": ["tensorflow"],
    "PyTorch": ["pytorch"],
    "scikit-learn": ["scikit-learn", "sklearn"],
    "pandas": ["pandas"],
    "NumPy": ["numpy"],
    "LangChain": ["langchain"],
    "MLflow": ["mlflow"],
    "Apache Spark": ["apache spark", "pyspark"],
    "Apache Kafka": ["apache kafka", "kafka"],
    "Apache Airflow": ["apache airflow", "airflow"],
    "Hadoop": ["hadoop"],
    "Databricks": ["databricks"],
    "Snowflake": [],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb"],
    "Redis": ["redis"],
    "Elasticsearch": ["elasticsearch"],
    "Jira": ["jira"],
    "Figma": ["figma"],
    "Canva": [],
    "Photoshop": ["adobe photoshop", "photoshop"],
    "Adobe Illustrator": ["adobe illustrator"],
    "AutoCAD": ["autocad"],
    "SolidWorks": ["solidworks"],
    "Revit": ["revit"],
    "Salesforce": ["salesforce"],
    "SAP": [],
    "Microsoft Excel": ["microsoft excel", "ms excel"],
    "Microsoft Word": ["microsoft word", "ms word"],
    "PowerPoint": ["powerpoint"],
    "Microsoft Office": ["microsoft office", "ms office", "pack office"],
}
CAPITALISED = {
    "React": ["React"],
    "Flask": ["Flask"],
    "Apache Spark": ["Spark"],
    "Snowflake": ["Snowflake"],
    "Canva": ["Canva"],
    "SAP": ["SAP"],
    "Microsoft Excel": ["Excel"],
}


def _pattern(names, flags=0):
    longest_first = sorted(names, key=len, reverse=True)
    alternatives = "|".join(re.escape(name) for name in longest_first)
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", flags)


_ANY_CASE = {name.casefold(): tool for tool, names in NAMES.items() for name in names}
_EXACT_CASE = {name: tool for tool, names in CAPITALISED.items() for name in names}
_FIND_ANY_CASE = _pattern(_ANY_CASE, re.IGNORECASE)
_FIND_EXACT_CASE = _pattern(_EXACT_CASE)


def find_tools(text: str) -> list[str]:
    """The words of the text that name a known tool, in reading order."""
    matches = [*_FIND_ANY_CASE.finditer(text), *_FIND_EXACT_CASE.finditer(text)]
    return [match[0] for match in sorted(matches, key=lambda match: match.start())]


def tool_named(mention: str) -> str | None:
    """The tool a mention stands for, if it is one: "k8s" gives "Kubernetes"."""
    wanted = mention.casefold()
    capitalised = {name.casefold(): tool for name, tool in _EXACT_CASE.items()}
    return _ANY_CASE.get(wanted) or capitalised.get(wanted)
