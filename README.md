\# 🏙️ NagarSetu – AI-Powered Municipal Complaint Management System



NagarSetu is an AI-powered municipal complaint management platform designed to connect citizens with municipal authorities through a digital complaint resolution system.



The platform allows citizens to register complaints related to civic issues, while an intelligent classification engine helps identify the appropriate municipal department for complaint assignment.



\## 🎯 Project Objective



The main objective of NagarSetu is to make municipal complaint management more transparent, efficient, accessible, and citizen-friendly.



It aims to reduce manual complaint classification, improve complaint tracking, and simplify communication between citizens and municipal departments.



\## ✨ Key Features



\### 👤 Citizen Module

\- Citizen registration and login.

\- Citizen dashboard.

\- Submit municipal complaints.

\- Upload complaint images.

\- View personal complaints.

\- Track complaint status.

\- View complaint details and history.

\- Receive notifications.



\### 🤖 AI-Based Complaint Classification

\- Automatic department prediction using NLP.

\- Text-based complaint classification.

\- Support for similar words and Hinglish expressions.

\- Fuzzy matching for better complaint understanding.

\- Confidence-based classification and review handling.

\- Support for identifying multiple civic issues.



\### 🏢 Municipal Complaint Management

\- Department-based complaint assignment.

\- Complaint status management.

\- Complaint tracking and history.

\- Notification system.



\### ⭐ Feedback Module

\- Citizens can provide feedback after complaint resolution.

\- Feedback data can support future service-quality analysis.



\## 🛠️ Technology Stack



| Component | Technology |

|---|---|

| Backend | Python, Django |

| Frontend | HTML, CSS, JavaScript |

| Database | SQLite |

| AI / NLP | Scikit-learn, TF-IDF, Logistic Regression |

| Text Processing | RapidFuzz, Custom Hinglish Normalizer |

| Machine Learning Model | Joblib |

| Version Control | Git and GitHub |

| Development Environment | VS Code / Antigravity |



\## 🧠 AI Classification Workflow



1\. Citizen submits a complaint with a title and description.

2\. The NLP engine processes and normalizes the complaint text.

3\. The classification model predicts the relevant municipal department.

4\. Confidence and matching rules are evaluated.

5\. The complaint is assigned to the predicted department or flagged for review.

6\. The citizen receives a notification about the complaint submission.



\## 📁 Project Structure



```text

NagarSetu/

│

├── accounts/              # User authentication and registration

├── citizen/               # Citizen dashboard

├── complaints/            # Complaint management

├── departments/           # Municipal department management

├── feedback/              # Citizen feedback

├── nlp\_engine/            # AI/NLP classification engine

│   ├── data/               # Complaint datasets and language resources

│   ├── classifier.py      # Classification logic

│   ├── normalizer.py      # Text normalization

│   └── segmenter.py       # Complaint segmentation

│

├── notifications/         # Notification management

├── config/                # Django project configuration

├── static/                # CSS and static resources

├── templates/             # HTML templates

├── manage.py              # Django management utility

├── .gitignore

└── README.md

```



\## ⚙️ Installation and Setup



\### 1. Clone the Repository



```bash

git clone git@github-new:sarvesh-2307/-NagarSetu.git

```



Alternatively, clone using the HTTPS repository URL.



\### 2. Open Project Directory



```bash

cd -NagarSetu

```



\### 3. Create a Virtual Environment



```bash

python -m venv .venv

```



\### 4. Activate Virtual Environment (Windows)



```cmd

.venv\\Scripts\\activate

```



\### 5. Install Dependencies



```bash

pip install Django==5.2.19 scikit-learn joblib rapidfuzz

```



\### 6. Configure Environment Variable



Generate a Django secret key and save it as an environment variable. Do not commit secret keys to GitHub.



For Windows PowerShell:



```powershell

$env:DJANGO\_SECRET\_KEY = python -c "from django.core.management.utils import get\_random\_secret\_key; print(get\_random\_secret\_key())"

```



\### 7. Apply Database Migrations



```bash

python manage.py migrate

```



\### 8. Run Development Server



```bash

python manage.py runserver

```



\### 9. Open in Browser



```text

http://127.0.0.1:8000/

```



\## 🔐

