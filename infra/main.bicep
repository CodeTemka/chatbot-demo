targetScope = 'resourceGroup'

@description('Environment name used to generate unique resource names.')
param environmentName string

@description('Azure region for resources.')
param location string = resourceGroup().location

@description('Optional explicit Container Registry name.')
param containerRegistryName string = ''

@description('Optional explicit Container Apps Environment name.')
param containerEnvironmentName string = ''

@description('Optional explicit Container App name.')
param containerAppName string = ''

@description('Optional explicit Log Analytics workspace name.')
param logAnalyticsWorkspaceName string = ''

@description('Foundry project endpoint.')
param projectEndpoint string

@description('Chat deployment name.')
param chatDeploymentName string

@description('OpenAI API version.')
param openAIApiVersion string = '2024-10-21'

@description('Database path inside container.')
param chatbotDbPath string = '/tmp/chatbot.db'

@description('Default retrieval mode.')
@allowed([
  'hybrid'
  'vector'
])
param retrievalMode string = 'hybrid'

@description('Default retrieval top-k.')
param retrievalTopK int = 5

@description('Default chat history turns.')
param chatHistoryTurns int = 8

@description('Default assistant style.')
@allowed([
  'balanced'
  'concise'
  'mentor'
])
param assistantStyle string = 'balanced'

@description('Require auth on API endpoints.')
param authRequired bool = false

@description('Auth mode.')
@allowed([
  'dev'
  'entra'
])
param authMode string = 'dev'

@description('Serve built React frontend from FastAPI root route.')
param serveFrontendDist bool = true

@description('Optional Azure AI Search endpoint.')
param aiSearchEndpoint string = ''

@description('Optional Azure AI Search index name.')
param aiSearchIndexName string = ''

@description('Optional embedding deployment name for RAG.')
param embedDeploymentName string = ''

@description('Optional Azure OpenAI endpoint for API key mode.')
param azureOpenAiEndpoint string = ''

@secure()
@description('Optional Azure OpenAI API key for API key mode.')
param azureOpenAiApiKey string = ''

@secure()
@description('Optional Azure AI Search API key.')
param aiSearchApiKey string = ''

@description('Optional Entra tenant for bearer token validation.')
param azureTenantId string = ''

@description('Optional Entra app client id for bearer token validation.')
param azureClientId string = ''

@description('Optional Azure AI project resource id. Used for managed identity RBAC at the project resource-group scope.')
param aiProjectResourceId string = ''

@description('Optional Azure OpenAI resource id. Used for managed identity RBAC at resource scope.')
param azureOpenAiResourceId string = ''

@description('Optional Azure AI Search service resource id. Used for managed identity RBAC at resource scope.')
param aiSearchServiceResourceId string = ''

var suffix = toLower(uniqueString(subscription().subscriptionId, resourceGroup().id, environmentName))
var resolvedContainerRegistryName = !empty(containerRegistryName) ? containerRegistryName : 'cr${take(suffix, 18)}'
var resolvedContainerEnvironmentName = !empty(containerEnvironmentName) ? containerEnvironmentName : 'cae-${take(suffix, 18)}'
var resolvedContainerAppName = !empty(containerAppName) ? containerAppName : 'ca-api-${take(suffix, 16)}'
var resolvedLogAnalyticsWorkspaceName = !empty(logAnalyticsWorkspaceName) ? logAnalyticsWorkspaceName : 'law-${take(suffix, 18)}'

var azureAIDeveloperRoleId = '64702f94-c441-49e6-a78b-ef80e0188fee'
var cognitiveServicesOpenAIUserRoleId = 'a97b65f3-24c7-4388-baec-2e87135dc908'
var searchIndexDataReaderRoleId = '1407120a-92aa-4202-b7e9-c0e197c71c8f'

var aiProjectResourceParts = split(aiProjectResourceId, '/')
var hasAiProjectResourceScope = length(aiProjectResourceParts) > 4
var aiProjectSubscriptionId = hasAiProjectResourceScope ? aiProjectResourceParts[2] : subscription().subscriptionId
var aiProjectResourceGroupName = hasAiProjectResourceScope ? aiProjectResourceParts[4] : resourceGroup().name
var isAiProjectInCurrentScope = hasAiProjectResourceScope && toLower(aiProjectSubscriptionId) == toLower(subscription().subscriptionId) && toLower(aiProjectResourceGroupName) == toLower(resourceGroup().name)

var azureOpenAiResourceParts = split(azureOpenAiResourceId, '/')
var hasAzureOpenAiResourceScope = length(azureOpenAiResourceParts) > 8
var azureOpenAiSubscriptionId = hasAzureOpenAiResourceScope ? azureOpenAiResourceParts[2] : ''
var azureOpenAiResourceGroupName = hasAzureOpenAiResourceScope ? azureOpenAiResourceParts[4] : ''
var azureOpenAiResourceName = hasAzureOpenAiResourceScope ? azureOpenAiResourceParts[8] : ''
var isOpenAiInCurrentScope = hasAzureOpenAiResourceScope && toLower(azureOpenAiSubscriptionId) == toLower(subscription().subscriptionId) && toLower(azureOpenAiResourceGroupName) == toLower(resourceGroup().name)

var searchResourceParts = split(aiSearchServiceResourceId, '/')
var hasSearchResourceScope = length(searchResourceParts) > 8
var searchSubscriptionId = hasSearchResourceScope ? searchResourceParts[2] : ''
var searchResourceGroupName = hasSearchResourceScope ? searchResourceParts[4] : ''
var searchResourceName = hasSearchResourceScope ? searchResourceParts[8] : ''
var isSearchInCurrentScope = hasSearchResourceScope && toLower(searchSubscriptionId) == toLower(subscription().subscriptionId) && toLower(searchResourceGroupName) == toLower(resourceGroup().name)

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: resolvedLogAnalyticsWorkspaceName
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource containerRegistry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: resolvedContainerRegistryName
  location: location
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: true
  }
}

resource containerEnvironment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: resolvedContainerEnvironmentName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: listKeys(logAnalytics.id, '2022-10-01').primarySharedKey
      }
    }
  }
}

var acrCreds = listCredentials(containerRegistry.id, '2023-07-01')
var appSecretsBase = [
  {
    name: 'acr-password'
    value: acrCreds.passwords[0].value
  }
]
var appSecretsOpenAi = empty(azureOpenAiApiKey) ? [] : [
  {
    name: 'azure-openai-api-key'
    value: azureOpenAiApiKey
  }
]
var appSecretsSearch = empty(aiSearchApiKey) ? [] : [
  {
    name: 'azure-search-api-key'
    value: aiSearchApiKey
  }
]
var appSecrets = concat(appSecretsBase, appSecretsOpenAi, appSecretsSearch)

var appEnvBase = [
  {
    name: 'RUNNING_IN_PRODUCTION'
    value: 'true'
  }
  {
    name: 'SERVE_FRONTEND_DIST'
    value: serveFrontendDist ? 'true' : 'false'
  }
  {
    name: 'PROJECT_ENDPOINT'
    value: projectEndpoint
  }
  {
    name: 'AZURE_AI_CHAT_DEPLOYMENT_NAME'
    value: chatDeploymentName
  }
  {
    name: 'OPENAI_API_VERSION'
    value: openAIApiVersion
  }
  {
    name: 'CHATBOT_DB_PATH'
    value: chatbotDbPath
  }
  {
    name: 'RETRIEVAL_MODE'
    value: retrievalMode
  }
  {
    name: 'RETRIEVAL_TOP_K'
    value: string(retrievalTopK)
  }
  {
    name: 'CHAT_HISTORY_TURNS'
    value: string(chatHistoryTurns)
  }
  {
    name: 'ASSISTANT_STYLE'
    value: assistantStyle
  }
  {
    name: 'AUTH_REQUIRED'
    value: authRequired ? 'true' : 'false'
  }
  {
    name: 'AUTH_MODE'
    value: authMode
  }
]
var appEnvOptional = concat(
  empty(aiSearchEndpoint) ? [] : [
    {
    name: 'AZURE_AI_SEARCH_ENDPOINT'
    value: aiSearchEndpoint
    }
  ],
  empty(aiSearchIndexName) ? [] : [
    {
    name: 'AZURE_AI_SEARCH_INDEX_NAME'
    value: aiSearchIndexName
    }
  ],
  empty(embedDeploymentName) ? [] : [
    {
    name: 'AZURE_AI_EMBED_DEPLOYMENT_NAME'
    value: embedDeploymentName
    }
  ],
  empty(azureOpenAiEndpoint) ? [] : [
    {
    name: 'AZURE_OPENAI_ENDPOINT'
    value: azureOpenAiEndpoint
    }
  ],
  empty(azureOpenAiApiKey) ? [] : [
    {
    name: 'AZURE_OPENAI_API_KEY'
    secretRef: 'azure-openai-api-key'
    }
  ],
  empty(aiSearchApiKey) ? [] : [
    {
    name: 'AZURE_AI_SEARCH_API_KEY'
    secretRef: 'azure-search-api-key'
    }
  ],
  empty(azureTenantId) ? [] : [
    {
    name: 'AZURE_TENANT_ID'
    value: azureTenantId
    }
  ],
  empty(azureClientId) ? [] : [
    {
    name: 'AZURE_CLIENT_ID'
    value: azureClientId
    }
  ]
)
var appEnv = concat(appEnvBase, appEnvOptional)

resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: resolvedContainerAppName
  location: location
  tags: {
    'azd-service-name': 'api'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: containerEnvironment.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        {
          server: containerRegistry.properties.loginServer
          username: acrCreds.username
          passwordSecretRef: 'acr-password'
        }
      ]
      secrets: appSecrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: 'mcr.microsoft.com/k8se/quickstart:latest'
          env: appEnv
          probes: [
            {
              type: 'Startup'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 10
              periodSeconds: 10
              failureThreshold: 30
            }
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 30
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/ready'
                port: 8000
              }
              initialDelaySeconds: 20
              periodSeconds: 15
            }
          ]
          resources: {
            cpu: json('0.5')
            memory: '1.0Gi'
          }
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 2
      }
    }
  }
}

resource openAiAccount 'Microsoft.CognitiveServices/accounts@2023-05-01' existing = if (isOpenAiInCurrentScope) {
  name: azureOpenAiResourceName
}

resource aiSearchService 'Microsoft.Search/searchServices@2023-11-01' existing = if (isSearchInCurrentScope) {
  name: searchResourceName
}

resource roleAzureAIDeveloperOnProjectRg 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (isAiProjectInCurrentScope) {
  name: guid('${aiProjectSubscriptionId}/${aiProjectResourceGroupName}', resolvedContainerAppName, azureAIDeveloperRoleId)
  scope: resourceGroup()
  properties: {
    roleDefinitionId: subscriptionResourceId(aiProjectSubscriptionId, 'Microsoft.Authorization/roleDefinitions', azureAIDeveloperRoleId)
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource roleCognitiveServicesUserOnProjectRg 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (isAiProjectInCurrentScope) {
  name: guid('${aiProjectSubscriptionId}/${aiProjectResourceGroupName}', resolvedContainerAppName, cognitiveServicesOpenAIUserRoleId)
  scope: resourceGroup()
  properties: {
    roleDefinitionId: subscriptionResourceId(aiProjectSubscriptionId, 'Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAIUserRoleId)
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource roleCognitiveServicesUserOnOpenAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (isOpenAiInCurrentScope) {
  name: guid(azureOpenAiResourceId, resolvedContainerAppName, cognitiveServicesOpenAIUserRoleId)
  scope: openAiAccount
  properties: {
    roleDefinitionId: subscriptionResourceId(azureOpenAiSubscriptionId, 'Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAIUserRoleId)
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource roleSearchIndexDataReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (isSearchInCurrentScope) {
  name: guid(aiSearchServiceResourceId, resolvedContainerAppName, searchIndexDataReaderRoleId)
  scope: aiSearchService
  properties: {
    roleDefinitionId: subscriptionResourceId(searchSubscriptionId, 'Microsoft.Authorization/roleDefinitions', searchIndexDataReaderRoleId)
    principalId: containerApp.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

output AZURE_RESOURCE_GROUP string = resourceGroup().name
output AZURE_CONTAINER_REGISTRY_NAME string = containerRegistry.name
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = containerRegistry.properties.loginServer
output AZURE_CONTAINER_ENVIRONMENT_NAME string = containerEnvironment.name
output SERVICE_API_NAME string = containerApp.name
output SERVICE_API_URI string = 'https://${containerApp.properties.configuration.ingress.fqdn}'
output SERVICE_API_ENDPOINTS array = [
  'https://${containerApp.properties.configuration.ingress.fqdn}'
]
output SERVICE_API_RESOURCE_EXISTS bool = true
output SERVICE_API_IDENTITY_PRINCIPAL_ID string = containerApp.identity.principalId
