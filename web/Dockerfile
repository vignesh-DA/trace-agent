FROM node:22-slim AS deps
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json .
RUN npm install --no-fund --no-audit
FROM deps AS web
COPY . .
RUN npm run build
USER node
CMD ["npm","start"]
