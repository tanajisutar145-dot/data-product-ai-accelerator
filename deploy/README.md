# Running ProductForge on Databricks or Snowflake

ProductForge has two separate jobs on these platforms. Both are supported; only the first one needs this folder.

1. **Hosting the app itself** (this folder).
2. **Using the platform as the warehouse**: reading sources, deploying the generated DDL, and running the generated pipeline. This works today through Admin > Connections (Snowflake and Databricks), and the Pipeline stage writes MERGE SQL, PySpark (Databricks) and Snowpark (Snowflake) code for it.

> Status: these packaging files were written from the platforms' documented formats and have **not been run on a real Databricks or Snowflake account**. Treat the first deploy as a trial and expect to adjust names, paths and permissions.

## Storage

The app keeps its own database (SQLite) and uploaded files in the folder named by `PRODUCTFORGE_DATA` (default: `data/` in the project). Hosted containers lose local disk on restart, so point it at durable storage:

| Platform | Use |
| --- | --- |
| Databricks Apps | a Unity Catalog volume, for example `/Volumes/main/productforge/app_data` |
| Snowflake Container Services | the block volume in `spec.yaml`, mounted at `/data` |

SQLite is meant for one app instance. Do not scale to several replicas.

## Databricks Apps

1. Create a volume (`CREATE VOLUME main.productforge.app_data`) and grant the app's service principal read and write on it.
2. Copy the project to a workspace folder and copy `deploy/databricks/app.yaml` to the project root.
3. Create an app from that folder. It runs `python run.py` and listens on `DATABRICKS_APP_PORT`.
4. Sign in, open Admin > Connections, and add your Databricks SQL warehouse as a target (host, HTTP path, token or OAuth) and any sources.

## Snowflake (Snowpark Container Services)

1. Build and push the image (see the Dockerfile header) to an image repository in your account.
2. Edit the image path in `deploy/snowflake/spec.yaml`, then create a compute pool and `CREATE SERVICE ... FROM SPECIFICATION_FILE`.
3. Open the service endpoint, sign in, and add a Snowflake connection under Admin > Connections.

## Security checklist before real use

- Change every demo password and disable the demo users (Admin > Users).
- Put the app behind the platform's own sign-in; ProductForge's sign-in is a second layer, not a replacement.
- Store LLM keys as environment variables (Admin > AI and LLM keys > "environment variable") rather than in the app database.
