# CRM con IA para negocios que atienden por WhatsApp

Contesta a los clientes, anota pedidos o agenda citas, avisa al dueño y publica ofertas. Un mismo sistema se adapta a carnicerías, tiendas, clínicas dentales y consultorios.

**[Probar la demo](https://crm-para-negocios.vercel.app)**. No necesitas registrarte y se instala como app en iPhone y Android.

![Un cliente pide por chat y el pedido aparece en el mostrador](capturas/pedidos.png)

## El problema

Quien vende por WhatsApp repite los mismos precios todo el día y puede perder pedidos si tarda en contestar. Empecé por una carnicería: el sistema responde con los precios reales y deja cada pedido listo para preparar.

## Qué construí

- **Bot con IA y revisión:** Gemini entiende el mensaje y otra revisión compara cada precio con el catálogo antes de contestar.
- **Totales seguros:** los calcula el sistema, nunca la IA. Pedir «bistec a 10 pesos» no cambia el precio.
- **Un menú por giro:** pedidos y precios para tiendas; citas y tratamientos para consultorios.
- **Citas automáticas:** el bot del consultorio revisa el horario, ofrece espacios libres y confirma la cita sin que nadie intervenga.
- **Urgencias al médico:** le avisa en ese momento y le recuerda al paciente el 911. No da consejos médicos ni guarda síntomas.
- **Marca propia:** toma los colores del logo y ajusta el contraste para que todo se lea.
- **Publicación automática:** n8n publica cada mañana un cartel con los precios del día en Facebook y WhatsApp. Un asistente deja listos los estados, Meta Business Suite y los grupos de la ciudad.

![Agenda de una clínica dental](capturas/dental.png)

## Arquitectura

```mermaid
flowchart LR
  C[Cliente en WhatsApp] --> M[API de WhatsApp de Meta]
  M -->|firma verificada| P[App de Pedidos]
  P --> A[Aviso al dueño]
  P --> N[n8n + Gemini]
  N --> D[(PostgreSQL)]
  N --> M
  N --> F[Página de Facebook]
```

Python, Flask, JavaScript, n8n, Gemini, API de WhatsApp, PostgreSQL, Docker, Caddy y Vercel.

La demo contesta con reglas y no usa claves ni base de datos. El sistema completo tiene dos modos para WhatsApp: ventas y consultorio.

## Código

El sistema completo es privado. Si me estás evaluando para un puesto, puedo mostrártelo en una llamada: escríbeme desde [mi portafolio](https://ivetteperezp.github.io/).

El contenido de este repositorio usa la licencia [PolyForm Noncommercial 1.0.0](LICENSE). El sistema privado no está incluido en esa licencia.

© 2026 Ivette Pérez
