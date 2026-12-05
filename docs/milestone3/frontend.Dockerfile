FROM nginx:alpine

ARG VCS_REF
LABEL org.opencontainers.image.title="Blue Baboons frontend" \
      org.opencontainers.image.revision="${VCS_REF}"

COPY docs/milestone3/nginx.conf /etc/nginx/conf.d/default.conf
COPY app/frontend/ /usr/share/nginx/html/ui/
EXPOSE 80
