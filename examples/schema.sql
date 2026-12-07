CREATE TABLE repositories (
    name TEXT PRIMARY KEY NOT NULL
);

CREATE TABLE branches (
    repository TEXT NOT NULL REFERENCES repositories(name),
    name TEXT NOT NULL,
    PRIMARY KEY (repository, name)
);

CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    repository TEXT NOT NULL REFERENCES repositories(name),
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    UNIQUE (repository, source, target)
);
