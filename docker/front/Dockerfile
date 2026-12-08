# Étape 1 : Node construit le site React (fichiers statiques dans dist/)
FROM node:24-alpine AS build
WORKDIR /app

# D'abord les dépendances (mises en cache tant que package-lock.json ne change pas)
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Puis le code du front
COPY frontend/ ./

# Adresse de l'API vue depuis le navigateur, fixée au moment du build
ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

# Étape 2 : un petit serveur web (nginx) sert le site, sans Node
FROM nginx:1.30-alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
