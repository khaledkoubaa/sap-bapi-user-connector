from setuptools import setup, find_packages

setup(
    name="sap-bapi-user-connector",
    version="1.0.0",
    description="Python connector for SAP ECC user/role management via BAPI/RFC",
    author="Your Name",
    author_email="your.email@example.com",
    packages=find_packages(),
    python_requires=">=3.10",
    install_requires=[
        "mysql-connector-python>=8.0.33",
        "PyYAML>=6.0.1",
        "requests>=2.31.0",
    ],
    extras_require={
        "sap": ["pyrfc>=3.3"],
        "dev": ["pytest>=7.4.0", "pytest-cov>=4.1.0", "mypy>=1.5.0", "flake8>=6.1.0"],
    },
    classifiers=[
        "Programming Language :: Python :: 3.10",
        "Topic :: System :: Systems Administration",
        "Topic :: Software Development :: Libraries :: Python Modules",
    ],
)
