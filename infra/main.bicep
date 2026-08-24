// Azure Container App for the ServiceNow MCP server.
// The server stores no ServiceNow credentials (per-user OAuth passthrough);
// its only required setting is the instance URL.
//
// Deploy:
//   az deployment group create -g <rg> -f infra/main.bicep \
//     -p containerImage=<registry>.azurecr.io/servicenow-mcp:latest \
//        serviceNowInstanceUrl=https://<instance>.service-now.com \
//        environmentId=<aca-managed-environment-resource-id>

@description('Name of the container app.')
param name string = 'servicenow-mcp'

@description('Location for the container app.')
param location string = resourceGroup().location

@description('Resource ID of an existing Container Apps managed environment.')
param environmentId string

@description('Fully qualified container image, e.g. myacr.azurecr.io/servicenow-mcp:latest')
param containerImage string

@description('ServiceNow instance base URL (https, no trailing slash).')
param serviceNowInstanceUrl string

@description('Container listen port.')
param port int = 8000

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: name
  location: location
  properties: {
    managedEnvironmentId: environmentId
    configuration: {
      ingress: {
        external: true
        targetPort: port
        transport: 'auto'
      }
    }
    template: {
      containers: [
        {
          name: name
          image: containerImage
          env: [
            { name: 'SERVICENOW_INSTANCE_URL', value: serviceNowInstanceUrl }
            { name: 'PORT', value: string(port) }
          ]
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: port }
              initialDelaySeconds: 5
              periodSeconds: 30
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 3
      }
    }
  }
}

output mcpServerUrl string = 'https://${app.properties.configuration.ingress.fqdn}/mcp'
