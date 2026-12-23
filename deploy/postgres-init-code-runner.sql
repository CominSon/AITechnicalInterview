-- БД для ephemeral SQL-прогонов из редактора интервью
SELECT 'CREATE DATABASE code_runner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'code_runner')\gexec
