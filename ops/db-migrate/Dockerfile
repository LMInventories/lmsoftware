FROM postgres:18
COPY migrate.sh /migrate.sh
RUN chmod +x /migrate.sh
ENTRYPOINT ["/bin/bash", "/migrate.sh"]
