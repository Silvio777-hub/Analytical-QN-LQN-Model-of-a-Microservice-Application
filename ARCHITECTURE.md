# Architecture & Data Flow

## 1. Service Call Graph & Data Flow

```text
  Locust (loadgenerator)
         │
         ▼
     [Frontend] ──────────────────────────────────────────────────┐
      │   │   │   │   │   │                                       │
      │   │   │   │   │   ▼                                       ▼
      │   │   │   │   └─► [CheckoutService] ──► [PaymentService]  [ShippingService]
      │   │   │   │         │    │    │    │    ▲
      │   │   │   │         │    │    │    └────┴──► [EmailService]
      │   │   │   ▼         │    │    ▼
      │   │   │  [AdService] │   [CartService] ──► [Redis]
      │   │   ▼             │         ▲
      │   │  [RecommendationService] ─┼──► [ProductCatalogService]
      │   ▼                           │
      └──► [CurrencyService] ◄────────┘

  Telemetry & Analytical Pipeline:
  Online Boutique (Docker) ─► OTel Collector ─► Jaeger / Prometheus
        │
        ▼ (Oct 8, 2026 run: 687 traces / 6,642 spans)
  data/raw/ ─► scripts/data_collection/ ─► data/processed/ + scripts/model/queueing_network_parameters.json
                                                    │
                                                    ▼
                                     scripts/model/mva_solver.py (M/M/1 & M/M/c Erlang-C)
                                                    │
                                                    ▼
                                     results/*.json + scripts/api/app.py + validation/
```

## 2. The 11 Modeled Service Centres

1. `Frontend` (HTTP gateway, external arrivals $\lambda_0$)
2. `ProductCatalogService` (gRPC product lookup)
3. `CurrencyService` (gRPC currency conversion)
4. `CartService` (gRPC shopping cart)
5. `RecommendationService` (gRPC product recommendations)
6. `AdService` (gRPC contextual ads)
7. `CheckoutService` (gRPC order orchestration)
8. `ShippingService` (gRPC shipping quotes)
9. `PaymentService` (gRPC payment processing)
10. `EmailService` (gRPC order confirmation)
11. `Redis` (in-memory cart store; 2.0 ms configured baseline)
