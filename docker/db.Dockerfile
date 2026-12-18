# PostgreSQL с pgvector и снимком базы ИАС. Снимок кладётся в контекст сборки:
#   docker exec biblio-db pg_dump -U postgres -d university_library_db --no-owner --no-privileges > <ctx>/university_library_db.sql
#   docker buildx build --platform linux/amd64 -f docker/db.Dockerfile -t ias-db <ctx>
FROM pgvector/pgvector:pg18
ENV POSTGRES_PASSWORD=postgres \
    POSTGRES_DB=university_library_db
COPY university_library_db.sql /docker-entrypoint-initdb.d/10-university_library_db.sql
