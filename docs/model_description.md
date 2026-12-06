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
- **Queue Type**: M/M/1 (single server, $c_i = 1$) or M/M/c (multi-server Erlang-C, $c_i > 1$), exponential service times, Poisson arrivals.

### 3.2 Service Centres

Each configured service centre is modelled as an M/M/1 ($c_i = 1$) or M/M/c ($c_i > 1$) queue. The canonical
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

### 4.4 Mean Response Time (M/M/1 and M/M/c Erlang-C)

For a centre with $c_i$ parallel servers, offered load $a_i = \lambda_i S_i$, and per-server utilization $\rho_i = a_i / c_i < 1$:

- **Single server ($c_i = 1$, M/M/1)**:

```
Rᵢ = Sᵢ / (1 − ρᵢ)
```

- **Multi-server ($c_i > 1$, M/M/c via Erlang-C)**:

```
C(c, a) = [(a^c / c!) * (c / (c - a))] / [sum_{k=0}^{c-1} (a^k / k!) + (a^c / c!) * (c / (c - a))]
Rᵢ = Sᵢ + (C(cᵢ, aᵢ) · Sᵢ) / (cᵢ · (1 − ρᵢ))
```

For $c_i = 1$, $C(1, a_i) = \rho_i$ and the M/M/c formula reduces identically to $R_i = S_i / (1 - \rho_i)$. Both include service time and queueing waiting time.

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
3. **FCFS & infinite buffer**: Requests are served First-Come-First-Served with
   no finite queue drops.
4. **Independence**: Service times are independent across requests and centres.
5. **Steady-state & stability**: The system is in steady-state with $\rho_i < 1$
   at every service centre.
6. **No resource contention**: Each service centre is modelled independently
   (no CPU/memory sharing effects between co-located services).
7. **Multi-server support**: Each microservice defaults to $c_i = 1$ and can be
   scaled to $c_i > 1$ via M/M/c Erlang-C (`--replicas` or API `replicas`).
8. **Not modelled**: Retries, request timeouts, garbage-collection pauses,
   network congestion/propagation latency, and synchronous fan-out blocking.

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
