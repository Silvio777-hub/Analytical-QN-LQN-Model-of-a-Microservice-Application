# Model Description: Analytical QN Model of Google Online Boutique

## 1. Introduction

This document describes the Open Queueing Network (QN) model constructed for
the **Google Online Boutique** microservice application. The model represents
each microservice as a service centre and computes steady-state performance
metrics using **Mean Value Analysis (MVA)**.

## 2. System Architecture

Google Online Boutique consists of **11** microservices that process web requests
for an e-commerce application:

```mermaid
graph TD
    User((User Request)) --> Frontend[Frontend]
    
    subgraph "Core Services"
        Frontend --> ProductCatalog[ProductCatalogService]
        Frontend --> Currency[CurrencyService]
        Frontend --> Cart[CartService]
        Frontend --> Recommendation[RecommendationService]
        Frontend --> Ad[AdService]
        Frontend --> Checkout[CheckoutService]
    end
    
    subgraph "Internal Dependencies"
        Cart --> Redis[(Redis)]
        Recommendation --> ProductCatalog
        Checkout --> ProductCatalog
        Checkout --> Currency
        Checkout --> Cart
        Checkout --> Shipping[ShippingService]
        Checkout --> Payment[PaymentService]
        Checkout --> Email[EmailService]
        Frontend --> Shipping
    end

    style Frontend fill:#f9f,stroke:#333,stroke-width:4px
    style User fill:#fff,stroke:#333,stroke-dasharray: 5 5
```

## 3. Queueing Network Model

### 3.1 Model Type

- **Open Queueing Network**: External arrivals enter the system and eventually
  depart after being served.
- **Queue Discipline**: First-Come-First-Served (FCFS) at all centres.
- **Queue Type**: M/M/1 (single server, exponential service times, Poisson arrivals)
  for each service centre.

### 3.2 Service Centres

Each configured service centre is modelled as an M/M/1 queue. The canonical
values below are loaded from
[`scripts/model/queueing_network_parameters.json`](../scripts/model/queueing_network_parameters.json);
that file is the source of truth for the solver.

| Index | Service Centre | Service Time S_i (ms) | Provenance |
|---:|---|---:|---|
| 0 | Frontend | 18.880 | Trace-derived model input |
| 1 | ProductCatalogService | 0.324 | Trace-derived model input |
| 2 | CurrencyService | 1.603 | Trace-derived model input |
| 3 | CartService | 35.229 | Trace-derived model input |
| 4 | RecommendationService | 3.828 | Trace-derived model input |
| 5 | AdService | 19.882 | Trace-derived model input |
| 6 | CheckoutService | 33.522 | Trace-derived model input |
| 7 | ShippingService | 13.445 | Trace-derived model input |
| 8 | PaymentService | 47.942 | Trace-derived model input |
| 9 | EmailService | 1.293 | Trace-derived model input |
| 10 | Redis | 2.000 | Configured/default baseline; not trace-measured |

These are configured mean service-time inputs, not queueing-inclusive response
times. The Redis value is a baseline rather than an empirical trace estimate.

### 3.3 Routing Matrix

The routing matrix **P** defines the probability of a request transitioning
from centre *i* to centre *j* after service. Non-zero transitions in the
canonical matrix are:

| From | To and probability |
|---|---|
| Frontend | ProductCatalogService 0.5337; CurrencyService 0.2742; CartService 0.0348; RecommendationService 0.0898; AdService 0.0218; CheckoutService 0.0367; ShippingService 0.0091 |
| CartService | Redis 0.95 |
| RecommendationService | ProductCatalogService 1.0 |
| CheckoutService | ProductCatalogService 0.3658; CurrencyService 0.08; CartService 0.1391; ShippingService 0.1391; PaymentService 0.1384; EmailService 0.1377 |

All other transitions are zero. Rows summing to one indicate those requests
continue to another centre; rows summing below one also allow system exit.

### 3.4 External Arrivals

Only the **Frontend** receives external arrivals:

```
λ₀ = [λ, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
```

where **λ** is the total external arrival rate in requests per second.

## 4. Solution Method: Mean Value Analysis (MVA)

### 4.1 Traffic Equations

The internal arrival rate at each centre is solved from:

```
λᵢ = λ₀ᵢ + Σⱼ λⱼ · P[j][i]
```

In matrix form: **λ = λ₀ + Pᵀ · λ**, solved as **(I − Pᵀ) · λ = λ₀**

### 4.2 Visit Ratios

The visit ratio Vᵢ represents the average number of visits to centre *i*
per external arrival:

```
Vᵢ = λᵢ / Σₖ λ₀ₖ
```

### 4.3 Utilization

For centre \(i\) with \(c_i\) parallel servers, per-server utilization is:

```
ρᵢ = λᵢ · Sᵢ / cᵢ
```

For \(c_i=1\), this reduces to \(\rho_i=\lambda_i S_i\).

**Stability condition**: \(\rho_i < 1\) for all *i* (otherwise the centre is
unstable).

### 4.4 Mean Response Time

For an M/M/1 queue (\(c_i=1\)):

```
Rᵢ = Sᵢ / (1 − ρᵢ)
```

This includes both service time and waiting time.

### 4.5 Mean Number in System

By Little's Law:

```
Nᵢ = λᵢ · Rᵢ
```

For M/M/1 only, this is also \(N_i=\rho_i/(1-\rho_i)\).

### 4.6 End-to-End Response Time

The system response time (end-to-end latency per external request) is:

```
R_sys = Σᵢ Vᵢ · Rᵢ
```

### 4.7 System Throughput

The system throughput equals the total external arrival rate:

```
X_sys = Σₖ λ₀ₖ = λ
```

## 5. Assumptions and Simplifications

1. **Poisson arrivals**: External arrivals follow a Poisson process (reasonable
   for aggregated web traffic).
2. **Exponential service times**: Service times are exponentially distributed
   (simplification — real distributions may be heavier-tailed).
3. **Independence**: Service times are independent across requests and centres.
4. **Steady-state**: The system is in steady-state (workload is stationary).
5. **No resource contention**: Each service centre is modelled independently
   (no CPU/memory sharing effects between co-located services).
6. **Single server per centre**: Each microservice has one instance (can be
   extended to M/M/c for replicated services).
7. **No network delays**: Network latency between services is negligible
   compared to processing time.

## 6. Limitations and Discussion

- **Real service time distributions** may not be exponential. Heavy-tailed
  distributions would lead to higher response times than predicted.
- **Correlated arrivals** (e.g., bursty traffic) violate the Poisson assumption
  and can cause higher queueing delays.
- **Resource contention** in containerized environments (CPU throttling, memory
  pressure) is not captured by this model.
- **Cold start effects** and container scaling delays are not modelled.
- The validation section compares predictions against empirical measurements
  to quantify these modelling errors.
