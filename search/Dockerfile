# 로컬과 CI에서 쓰는 검색 엔진. 한국어를 낱말로 나누는 Nori를 넣는다
FROM opensearchproject/opensearch:3.10.1
RUN bin/opensearch-plugin install --batch analysis-nori
# 밖에 포트를 열지 않고 노트북에서 도니 인증을 끄고 메모리를 작게 잡는다.
# 디스크가 거의 찬 노트북에서도 색인을 만들 수 있게 여유 공간 검사를 끈다
ENV discovery.type=single-node \
    cluster.routing.allocation.disk.threshold_enabled=false \
    DISABLE_SECURITY_PLUGIN=true \
    DISABLE_INSTALL_DEMO_CONFIG=true \
    DISABLE_PERFORMANCE_ANALYZER_AGENT_CLI=true \
    OPENSEARCH_JAVA_OPTS="-Xms512m -Xmx512m"
