{
  "taskGroups": [{
    "taskSpec": {
      "runnables": [{
        "container": {
          "imageUri": "${IMAGEN}",
          "entrypoint": "python",
          "commands": ["-m", "fabrica", "${ETAPA}"]
        },
        "environment": {
          "variables": {
            "EYF_ENTRADA": "gs://${BUCKET_ENTRADA}",
            "EYF_DATOS": "gs://${BUCKET_DATOS}",
            "EYF_MODELOS": "gs://${BUCKET_MODELOS}",
            "EYF_SALIDAS": "gs://${BUCKET_SALIDAS}"
          }
        }
      }],
      "maxRetryCount": 3,
      "lifecyclePolicies": [{
        "action": "RETRY_TASK",
        "actionCondition": {"exitCodes": [50001]}
      }],
      "maxRunDuration": "86400s"
    },
    "taskCount": 1
  }],
  "allocationPolicy": {
    "instances": [{"policy": {"machineType": "${MAQUINA}", "provisioningModel": "SPOT"}}],
    "serviceAccount": {"email": "${SA_FABRICA}"}
  },
  "logsPolicy": {"destination": "CLOUD_LOGGING"}
}
