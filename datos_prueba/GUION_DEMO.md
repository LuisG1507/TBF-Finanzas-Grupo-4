# Guion de demostración

Flujo para mostrar al profesor que Bizon calcula lo mismo que las fórmulas del curso. La clienta tiene como tasa compensatoria una **efectiva bimestral (TEB) de 1.6 %**, cuya TEA es **9.9922909 %**. Todos los valores de esta guía salen de `python -m datos_prueba.pruebas_http.flujo_demo`, que corre el mismo flujo por la API y compara cada cifra con la fórmula del curso calculada por separado.

Antes de la exposición, conviene correr también la verificación de ejercicios de práctica (ver al final).

## Datos del caso

| Dato | Valor |
|---|---|
| Tienda | Bodega Santa Rosa |
| Producto | Congeladora pequeña, precio de lista S/ 1,000.00, permite cuotas |
| Clienta | Carmen Ríos, DNI 70000001 |
| Límite de crédito | S/ 2,000.00, máximo 3 cuotas |
| Ciclo mensual | cierra el día 20 a las 18:00 y paga hasta el día 26 |
| Vigente desde | 01/09/2026 |
| Tasa compensatoria | **efectiva bimestral (60 días) 1.6 %** |
| Tasa moratoria | nominal anual 10 %, capitalización diaria |
| Compra | 1 congeladora el **15/09/2026 10:00**, en **3 cuotas** |

## Paso a paso en la aplicación

### 1. Administrador del sistema: crear la tienda
Entrar con el administrador del sistema → **Tiendas** → **Nueva tienda**: RUC 20600000001, Bodega Santa Rosa, giro Bodega, con su usuario administrador.

### 2. Administrador de la tienda: producto y clienta
- **Productos** → crear una marca y un proveedor, luego **Nuevo producto**. Usa el código `DEM-01`, nombre Congeladora pequeña, unidad UND, precio de contado S/ 950.00 y precio de lista S/ 1,000.00. Habilita la venta en cuotas.
- **Clientes** → **Nuevo cliente** con los datos de la tabla. En la tasa compensatoria elegir *Efectiva*, 1.6 % y plazo *bimestral*.

> **Ojo con la fecha:** en **Vigente desde** pon **01/09/2026**. Si se deja la fecha de hoy, la condición no rige el 15/09 y la compra se rechaza con «El cliente no tenía una condición de crédito vigente el 2026-09-15».

**Qué decir:** la tasa se guarda tal como se pacta (efectiva bimestral) y el sistema la convierte al período de pago cuando hace falta.

### 3. Nueva compra: simulación con gracia
**Nueva compra** → clienta Carmen, fecha 15/09/2026 10:00, la congeladora y 3 cuotas con 0 meses de gracia total y parcial → **Simular compra**.

| Qué muestra Bizon | Valor | Fórmula del curso |
|---|---:|---|
| Días de gracia | 11 | del 15 al 26 de setiembre |
| TEM equivalente | 0.7968253 % | (1 + 1.6 %)^(30/60) − 1 |
| Capital capitalizado C' | S/ 1,002.91 | 1,000 × (1 + TEM)^(11/30) |
| Cuota R | S/ 339.65 | C' × TEM × (1+TEM)^3 / ((1+TEM)^3 − 1) |
| TCEA | 9.9871186 % | ≈ TEA de la tasa pactada, 9.9922909 % |

| N° | Vence | Interés | Amortización | Cuota | Saldo final |
|---:|---|---:|---:|---:|---:|
| 1 | 26/10/2026 | 7.99 | 331.66 | 339.65 | 671.25 |
| 2 | 26/11/2026 | 5.35 | 334.30 | 339.65 | 336.95 |
| 3 | 26/12/2026 | 2.68 | 336.95 | 339.63 | 0.00 |

**Qué decir:** sin comisiones ni seguros, la TCEA debe ser la TEA de la tasa pactada; la del sistema solo se aparta en milésimas porque las cuotas se cobran redondeadas a céntimos. Si Carmen tiene la aceptación pendiente, entra como ella en **Mi cuenta → Revisar y aceptar**, marca las dos casillas y confirma. Vuelve a la sesión de la bodega, pulsa **Volver a simular** y luego **Registrar compra**.

### 4. Estados de cuenta
**Estados de cuenta** → **Generar estados** para setiembre (no emite nada: la primera cuota vence en octubre) y luego para octubre. El de octubre trae la primera cuota: **S/ 339.65**, a pagar hasta el 26/10/2026.

### 5. Pago con atraso: mora y prelación
**Registrar pago** → clienta Carmen, fecha en que paga **02/11/2026**.

| Qué muestra Bizon | Valor | Fórmula del curso |
|---|---:|---|
| Días de mora (30/360) | 6 | del 26/10 al 02/11 |
| Interés moratorio | S/ 0.57 | 339.65 × ((1 + 10 %/360)^6 − 1) |
| Compensatorio por atraso | S/ 0.54 | 339.65 × ((1 + 1.6 %)^(6/60) − 1) |
| Total a pagar | S/ 340.76 | |

1. Escribir **340.75** y registrar: Bizon lo **rechaza** porque no acepta pagos parciales.
2. Escribir **350.76**: el aviso en vivo indica **S/ 10.00 de vuelto**. Registrar: el pago se aplica primero a la mora (S/ 0.57), luego al interés y al capital, y el estado queda **Pagado**.

### 6. Pago puntual
Generar el estado de noviembre y pagarlo con fecha **26/11/2026**: la mora es **S/ 0.00**.

### 7. La clienta
Cerrar sesión y entrar como Carmen → **Mi cuenta**: cuotas 1 y 2 pagadas, la de diciembre pendiente, y saldo de capital **S/ 336.95**, el saldo final de la cuota 2 del cronograma.

## Verificación de ejercicios de práctica

Con la API corriendo:

```
python datos_prueba/verificar_casos.py --archivo casos_practica.json
```

Resuelve con el motor del sistema 16 ejercicios propios, del tipo que se trabaja en el curso, y compara **28 valores con lo que dan las fórmulas: todos coinciden**.

| Grupo | Qué se comprueba |
|---|---|
| Conversión de tasas (10) | TEB, TEM, TNA y TNM con capitalización diaria, quincenal y mensual, a TEA, TEC (120 días) y TES |
| TIR (4) | La TIR de cuatro proyectos con flujos anuales; el cálculo de TCEA es la TIR anual de los flujos |
| Método francés (2) | Cupones de bonos: el interés del período de gracia parcial, la cuota fija, la amortización y los saldos |

No se incluyeron VAN, B/C, PRD, CAUE, Gordon-Shapiro ni WACC porque el sistema no los calcula: no forman parte del alcance de un crédito de bodega.
