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


# One line on each tool, in English and French: what the quiz tells the model about it.
DESCRIPTIONS = {
    "Docker": (
        "Packages an application with what it needs into containers that run the same everywhere.",
        "Emballe une application et ses dépendances dans des conteneurs qui tournent partout de la même façon.",
    ),
    "Kubernetes": (
        "Runs and scales containers across several machines.",
        "Fait tourner et grandir des conteneurs sur plusieurs machines.",
    ),
    "AWS": (
        "Amazon's cloud services: servers, storage, databases and more, rented on demand.",
        "Les services cloud d'Amazon : serveurs, stockage, bases de données, loués à la demande.",
    ),
    "Microsoft Azure": (
        "Microsoft's cloud platform for servers, data and applications.",
        "La plateforme cloud de Microsoft pour les serveurs, les données et les applications.",
    ),
    "Google Cloud": (
        "Google's cloud platform for servers, data and applications.",
        "La plateforme cloud de Google pour les serveurs, les données et les applications.",
    ),
    "Terraform": (
        "Describes cloud infrastructure in code files and creates it from them.",
        "Décrit l'infrastructure cloud dans des fichiers de code et la crée à partir d'eux.",
    ),
    "Ansible": (
        "Automates the configuration of servers with readable task files.",
        "Automatise la configuration de serveurs avec des fichiers de tâches lisibles.",
    ),
    "Jenkins": (
        "An automation server that builds, tests and deploys code.",
        "Un serveur d'automatisation qui compile, teste et déploie le code.",
    ),
    "GitHub Actions": (
        "Automated workflows that run on events of a GitHub repository.",
        "Des automatisations déclenchées par les événements d'un dépôt GitHub.",
    ),
    "GitLab CI": (
        "GitLab's pipelines that build, test and deploy after each change.",
        "Les pipelines de GitLab qui compilent, testent et déploient après chaque changement.",
    ),
    "Git": (
        "A version control system that records the history of files and merges branches.",
        "Un système de gestion de versions qui garde l'historique des fichiers et fusionne des branches.",
    ),
    "Linux": (
        "An open source operating system widely used on servers.",
        "Un système d'exploitation libre très utilisé sur les serveurs.",
    ),
    "Power BI": (
        "Microsoft's tool to model data and build interactive dashboards.",
        "L'outil de Microsoft pour modéliser des données et créer des tableaux de bord interactifs.",
    ),
    "Tableau": (
        "A tool to explore data visually and build dashboards.",
        "Un outil pour explorer des données visuellement et créer des tableaux de bord.",
    ),
    "React": (
        "A JavaScript library to build user interfaces from components.",
        "Une bibliothèque JavaScript pour construire des interfaces à partir de composants.",
    ),
    "Angular": (
        "A TypeScript framework to build web applications.",
        "Un framework TypeScript pour construire des applications web.",
    ),
    "Vue.js": (
        "A progressive JavaScript framework for user interfaces.",
        "Un framework JavaScript progressif pour les interfaces.",
    ),
    "Node.js": (
        "Runs JavaScript outside the browser, mostly on servers.",
        "Fait tourner JavaScript hors du navigateur, surtout sur des serveurs.",
    ),
    "Next.js": (
        "A React framework with routing and server-side rendering.",
        "Un framework React avec routage et rendu côté serveur.",
    ),
    "Spring Boot": (
        "A Java framework to build stand-alone web services quickly.",
        "Un framework Java pour créer vite des services web autonomes.",
    ),
    "Django": (
        "A Python web framework with an object-relational mapper and an admin site.",
        "Un framework web Python avec un ORM et une interface d'administration.",
    ),
    "Flask": (
        "A small Python framework for web applications and APIs.",
        "Un petit framework Python pour des applications web et des API.",
    ),
    "FastAPI": (
        "A Python framework for APIs that uses type hints to validate data.",
        "Un framework Python pour des API, qui valide les données grâce aux types.",
    ),
    "TypeScript": (
        "JavaScript with static types, compiled to JavaScript.",
        "JavaScript avec des types statiques, compilé en JavaScript.",
    ),
    "GraphQL": (
        "A query language for APIs where the client asks for exactly the fields it needs.",
        "Un langage de requêtes pour API où le client demande exactement les champs voulus.",
    ),
    "REST APIs": (
        "Web interfaces that expose resources through HTTP methods and status codes.",
        "Des interfaces web qui exposent des ressources avec les méthodes et codes HTTP.",
    ),
    "TensorFlow": (
        "Google's library to build and train neural networks.",
        "La bibliothèque de Google pour construire et entraîner des réseaux de neurones.",
    ),
    "PyTorch": (
        "A Python library for tensors, automatic differentiation and neural networks.",
        "Une bibliothèque Python de tenseurs, de différentiation automatique et de réseaux de neurones.",
    ),
    "scikit-learn": (
        "A Python library of classic machine learning models and evaluation tools.",
        "Une bibliothèque Python de modèles de machine learning classiques et d'évaluation.",
    ),
    "pandas": (
        "A Python library to load, clean and analyse tables of data.",
        "Une bibliothèque Python pour charger, nettoyer et analyser des tableaux de données.",
    ),
    "NumPy": (
        "The Python library for fast arrays and numerical computing.",
        "La bibliothèque Python des tableaux rapides et du calcul numérique.",
    ),
    "LangChain": (
        "A library to build applications around language models.",
        "Une bibliothèque pour construire des applications autour de modèles de langage.",
    ),
    "MLflow": (
        "Keeps track of machine learning experiments and model versions.",
        "Garde la trace des expériences de machine learning et des versions de modèles.",
    ),
    "Apache Spark": (
        "Processes very large data sets in parallel across a cluster.",
        "Traite de très gros volumes de données en parallèle sur un cluster.",
    ),
    "Apache Kafka": (
        "A distributed log that carries streams of events between systems.",
        "Un journal distribué qui transporte des flux d'événements entre systèmes.",
    ),
    "Apache Airflow": (
        "Schedules and monitors data pipelines written as Python graphs.",
        "Planifie et surveille des pipelines de données écrits comme des graphes Python.",
    ),
    "Hadoop": (
        "Stores and processes large data across many machines (HDFS, MapReduce).",
        "Stocke et traite de gros volumes sur plusieurs machines (HDFS, MapReduce).",
    ),
    "Databricks": (
        "A cloud platform for data engineering and machine learning built on Spark.",
        "Une plateforme cloud de data engineering et de machine learning bâtie sur Spark.",
    ),
    "Snowflake": (
        "A cloud data warehouse that separates storage from computing.",
        "Un entrepôt de données cloud qui sépare le stockage du calcul.",
    ),
    "PostgreSQL": (
        "An open source relational database with rich SQL and extensions.",
        "Une base de données relationnelle libre, au SQL riche et extensible.",
    ),
    "MySQL": (
        "A widely used open source relational database.",
        "Une base de données relationnelle libre très répandue.",
    ),
    "MongoDB": (
        "A database that stores documents shaped like JSON.",
        "Une base qui stocke des documents au format proche de JSON.",
    ),
    "Redis": (
        "An in-memory key-value store used for caching and queues.",
        "Un stockage clé-valeur en mémoire, pour les caches et les files.",
    ),
    "Elasticsearch": (
        "A search engine that indexes documents for fast full-text search.",
        "Un moteur de recherche qui indexe des documents pour la recherche plein texte.",
    ),
    "Jira": (
        "Tracks tasks, bugs and agile sprints of a team.",
        "Suit les tâches, les bugs et les sprints agiles d'une équipe.",
    ),
    "Figma": (
        "A collaborative tool to design interfaces and prototypes.",
        "Un outil collaboratif de conception d'interfaces et de prototypes.",
    ),
    "Canva": (
        "An online tool to create visuals from templates.",
        "Un outil en ligne pour créer des visuels à partir de modèles.",
    ),
    "Photoshop": (
        "Adobe's software to edit photos and images made of pixels.",
        "Le logiciel d'Adobe pour retoucher des photos et des images en pixels.",
    ),
    "Adobe Illustrator": (
        "Adobe's software to draw vector graphics such as logos.",
        "Le logiciel d'Adobe pour le dessin vectoriel, par exemple des logos.",
    ),
    "AutoCAD": (
        "Computer-aided design software for 2D and 3D technical drawings.",
        "Un logiciel de conception assistée pour les plans techniques en 2D et 3D.",
    ),
    "SolidWorks": (
        "3D computer-aided design software for mechanical parts.",
        "Un logiciel de CAO 3D pour les pièces mécaniques.",
    ),
    "Revit": (
        "Building information modelling software for architecture and construction.",
        "Un logiciel de modélisation BIM pour l'architecture et la construction.",
    ),
    "Salesforce": (
        "A platform to manage customers and sales (CRM).",
        "Une plateforme de gestion de la relation client et des ventes (CRM).",
    ),
    "SAP": (
        "Enterprise software that manages finance, stock and other processes (ERP).",
        "Un logiciel d'entreprise qui gère finances, stocks et autres processus (ERP).",
    ),
    "Microsoft Excel": (
        "A spreadsheet with formulas, pivot tables and charts.",
        "Un tableur avec formules, tableaux croisés dynamiques et graphiques.",
    ),
    "Microsoft Word": (
        "A word processor for documents, styles and mail merge.",
        "Un traitement de texte pour les documents, les styles et le publipostage.",
    ),
    "PowerPoint": (
        "Software to build slide presentations.",
        "Un logiciel pour créer des présentations en diapositives.",
    ),
    "Microsoft Office": (
        "Microsoft's office suite: documents, spreadsheets, slides and mail.",
        "La suite bureautique de Microsoft : documents, tableurs, diapositives et courrier.",
    ),
}


def tool_key(tool: str) -> str:
    """The identifier of a tool, as ESCO skills have theirs: "Apache Kafka" gives "tool:apache-kafka"."""
    return "tool:" + re.sub(r"[^a-z0-9]+", "-", tool.lower()).strip("-")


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
