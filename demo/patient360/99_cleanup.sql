-- Removes everything this demo created, including the tables the job loaded. Only schemas that start with p360_.
USE CATALOG workspace;
DROP SCHEMA IF EXISTS p360_gold CASCADE;
DROP SCHEMA IF EXISTS p360_silver CASCADE;
DROP SCHEMA IF EXISTS p360_bronze CASCADE;
DROP SCHEMA IF EXISTS p360_source CASCADE;
