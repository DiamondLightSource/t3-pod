# Run in a container

Pre-built containers with t3-pod and its dependencies already
installed are available on [Github Container Registry](https://ghcr.io/DiamondLightSource/t3-pod).

## Starting the container

To pull the container from github container registry and run:

```
$ docker run ghcr.io/diamondlightsource/t3-pod:latest --version
```

To get a released version, use a numbered release instead of `latest`.
