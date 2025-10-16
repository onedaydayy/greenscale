import logging
import kopf


@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    # Keep logs concise but informative during local dev.
    settings.posting.level = logging.INFO


@kopf.on.create('', 'v1', 'pods')
def pod_created(spec, name, namespace, logger, **kwargs):
    logger.info(f"Pod created: {namespace}/{name}")


@kopf.on.update('', 'v1', 'pods')
def pod_updated(spec, name, namespace, logger, **kwargs):
    logger.info(f"Pod updated: {namespace}/{name}")

