-- Validacao dos nomes de coluna assumidos pelo Desktop ao ler o ERP (Fase 0).
--
-- COMO USAR: rode numa base CEOSoftware real (SSMS ou Azure Data Studio) e envie
-- o resultado. So le metadados (INFORMATION_SCHEMA) — nao toca em dado nenhum.
--
-- O que estamos conferindo (assumido em desktop/src/app/infrastructure/erp/repository.py):
--   NotaSaida.CodCliente, NotaSaida.CodEndereco  <- a chave da logica de endereco
--   Clientes.CodCliente + CEP/Endereco/NumeroEnd/Bairro/Cidade/UF
--   ClientesEnderecosAdicionais.CodCliente, CodEndereco + os mesmos campos
--   Usuarios.EmpresasAutorizado, Usuarios.InativosN  <- Fase 2
--   Cargas.PlacaTransportador                        <- Fase 2
--   Transportadores.*                                <- Fase 2

SELECT
    c.TABLE_NAME   AS Tabela,
    c.COLUMN_NAME  AS Coluna,
    c.DATA_TYPE    AS Tipo,
    c.CHARACTER_MAXIMUM_LENGTH AS Tamanho,
    c.IS_NULLABLE  AS Aceita_Nulo
FROM INFORMATION_SCHEMA.COLUMNS c
WHERE c.TABLE_NAME IN (
        'NotaSaida',
        'NotaSaidaAdicionaisNFe',
        'Clientes',
        'ClientesEnderecosAdicionais',
        'Cargas',
        'Transportadores',
        'SerieNotaFiscal',
        'Usuarios'
      )
  AND (
        -- chaves de ligacao
        c.COLUMN_NAME LIKE 'Cod%'
        OR c.COLUMN_NAME LIKE '%Cliente%'
        -- campos de endereco
        OR c.COLUMN_NAME IN ('CEP', 'Endereco', 'NumeroEnd', 'Numero', 'Complemento',
                             'Bairro', 'Cidade', 'Municipio', 'UF', 'Estado')
        -- campos usados nos filtros e no card da entrega
        OR c.COLUMN_NAME IN ('Situacao', 'DataEmissao', 'DataAbertura', 'NomeCliente',
                             'PesoBruto', 'ValorTotal', 'NumPedido', 'PlacaVeiculo',
                             'PlacaTransportador', 'NFEChaveAcesso', 'TipoSerie')
        -- login / multi-empresa (Fase 2)
        OR c.COLUMN_NAME IN ('NomeUsuario', 'EmpresasAutorizado', 'InativosN',
                             'InativoSN', 'PDVGerenteSN')
      )
ORDER BY c.TABLE_NAME, c.COLUMN_NAME;


-- ---------------------------------------------------------------------------
-- Conferencia extra: como CodEndereco se distribui na pratica.
-- Confirma que "0 = endereco principal" e ">0 = adicional" bate com o dado real,
-- e mostra se existem NULLs (o COALESCE ja trata, mas e bom saber).
-- ---------------------------------------------------------------------------
SELECT
    CASE
        WHEN CodEndereco IS NULL THEN 'NULL'
        WHEN CodEndereco = 0     THEN '0 (principal)'
        ELSE '> 0 (adicional)'
    END AS Faixa,
    COUNT(*) AS Qtde
FROM NotaSaida WITH (NOLOCK)
WHERE DataEmissao >= DATEADD(month, -3, GETDATE())
GROUP BY
    CASE
        WHEN CodEndereco IS NULL THEN 'NULL'
        WHEN CodEndereco = 0     THEN '0 (principal)'
        ELSE '> 0 (adicional)'
    END;
