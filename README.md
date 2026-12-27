# Twiggy Genie

**AI-powered food ordering through natural-language chat and the Model Context Protocol (MCP).**

Twiggy Genie is a full-stack food-ordering platform built for the India AI Open competition. Users can discover restaurants, explore menus, manage their cart, preview orders, confirm placement, and track or cancel orders through an AI-powered assistant. The same commerce capabilities are exposed through an authenticated remote MCP server for compatible AI clients.

## Live Application

- **Web App:** https://divine-possibility-production-5e0a5e68.up.railway.app
- **Backend API:** https://twiggy-genie-production-c1b11477.up.railway.app
- **API Documentation:** https://twiggy-genie-production-c1b11477.up.railway.app/docs
- **MCP Endpoint:** https://twiggy-genie-production-c1b11477.up.railway.app/mcp
- **GitHub Repository:** https://github.com/Karan2916/twiggy-genie

## Features

- **Restaurant Discovery:** Search restaurants across six cities and filter menus by cuisine, dietary preference, allergens, price and availability.
- **User Authentication:** Sign up, log in and manage personalized profiles.
- **Personalized Preferences:** Configure city, address, dietary restrictions, allergens and default budget.
- **AI Conversational Ordering:** Interact with Genie using natural language to discover restaurants, explore menus and manage food orders.
- **Cart Management:** Add dishes and manage quantities through authenticated operations.
- **Order Management:** Preview, place, track and cancel eligible orders.
- **Food Safety Guardrails:** Dietary and allergen restrictions are enforced at the backend.
- **Remote MCP Integration:** Exposes commerce capabilities through an authenticated Streamable HTTP MCP server.

## Architecture

```mermaid
flowchart TD
    U[User] --> W[React Web App]
    W -->|REST API / Chat| B[FastAPI Backend]
    W -->|SSE Chat Stream| A[Genie AI Agent]
    A -->|Official MCP Client| M[MCP Server]
    M --> S[Shared Commerce Services]
    B --> S
    S --> D[(PostgreSQL)]
    A --> L[Azure AI Foundry GPT-4.1]
    S --> G[Food Safety Guardrails]
