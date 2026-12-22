"""Writes eval/golden.jsonl. Edit the lists here, then re-run: python eval/make_golden.py"""
import json
from pathlib import Path

C, T, S = "concepts/", "tasks/", "setup/"
ANSWERABLE = [  # (question, documents that contain the answer)
    ("Are Kubernetes Secrets encrypted by default?", [C + "configuration/secret", C + "security/secrets-good-practices"]),
    ("What is the difference between a ConfigMap and a Secret?", [C + "configuration/configmap", C + "configuration/secret"]),
    ("What happens when a container exceeds its memory limit?", [C + "configuration/manage-resources-containers", C + "workloads/pods/pod-qos"]),
    ("What are the three Pod QoS classes?", [C + "workloads/pods/pod-qos"]),
    ("What is the difference between a liveness probe and a readiness probe?", [C + "workloads/pods/probes"]),
    ("What phases can a Pod be in during its lifecycle?", [C + "workloads/pods/pod-lifecycle"]),
    ("How long is the default grace period when a Pod is terminated?", [C + "workloads/pods/pod-termination", C + "workloads/pods/pod-lifecycle"]),
    ("What are init containers used for?", [C + "workloads/pods/init-containers"]),
    ("How are sidecar containers different from init containers?", [C + "workloads/pods/sidecar-containers"]),
    ("When should I use a StatefulSet instead of a Deployment?", [C + "workloads/controllers/statefulset"]),
    ("How does a Deployment perform a rolling update?", [C + "workloads/controllers/deployment"]),
    ("How do I roll back a Deployment to a previous revision?", [C + "workloads/controllers/deployment"]),
    ("What does a DaemonSet do?", [C + "workloads/controllers/daemonset"]),
    ("How do I schedule a Job to run every night with cron syntax?", [C + "workloads/controllers/cron-jobs", T + "job/automated-tasks-with-cron-jobs"]),
    ("What does backoffLimit control in a Job?", [C + "workloads/controllers/job"]),
    ("How can finished Jobs be cleaned up automatically?", [C + "workloads/controllers/ttlafterfinished", C + "workloads/controllers/job"]),
    ("What is the difference between ClusterIP, NodePort and LoadBalancer Services?", [C + "services-networking/service"]),
    ("What is a headless Service?", [C + "services-networking/service", C + "services-networking/dns-pod-service"]),
    ("What DNS name does a Service get inside the cluster?", [C + "services-networking/dns-pod-service"]),
    ("What is the difference between Ingress and the Gateway API?", [C + "services-networking/gateway", C + "services-networking/ingress"]),
    ("Do I need an ingress controller for Ingress resources to work?", [C + "services-networking/ingress", C + "services-networking/ingress-controllers"]),
    ("How do network policies isolate pods?", [C + "services-networking/network-policies"]),
    ("What are EndpointSlices?", [C + "services-networking/endpoint-slices"]),
    ("What is the difference between a PersistentVolume and a PersistentVolumeClaim?", [C + "storage/persistent-volumes"]),
    ("What access modes can a PersistentVolume have?", [C + "storage/persistent-volumes"]),
    ("What is a StorageClass used for?", [C + "storage/storage-classes", C + "storage/dynamic-provisioning"]),
    ("What is an emptyDir volume and when is it deleted?", [C + "storage/volumes", C + "storage/ephemeral-volumes"]),
    ("How do volume snapshots work?", [C + "storage/volume-snapshots"]),
    ("How do taints and tolerations work?", [C + "scheduling-eviction/taint-and-toleration"]),
    ("What is node affinity?", [C + "scheduling-eviction/assign-pod-node"]),
    ("How do I spread pods evenly across zones?", [C + "scheduling-eviction/topology-spread-constraints"]),
    ("What is pod priority and preemption?", [C + "scheduling-eviction/pod-priority-preemption"]),
    ("What triggers node-pressure eviction?", [C + "scheduling-eviction/node-pressure-eviction"]),
    ("How does the kube-scheduler pick a node for a pod?", [C + "scheduling-eviction/kube-scheduler"]),
    ("What is a PodDisruptionBudget?", [C + "workloads/pods/disruptions", T + "run-application/configure-pdb"]),
    ("How does the Horizontal Pod Autoscaler decide how many replicas to run?", [C + "workloads/autoscaling/horizontal-pod-autoscale"]),
    ("What are the components of the Kubernetes control plane?", [C + "overview/components"]),
    ("What is the role of etcd in Kubernetes?", [C + "overview/components"]),
    ("What are namespaces used for?", [C + "overview/working-with-objects/namespaces"]),
    ("What is the difference between labels and annotations?", [C + "overview/working-with-objects/labels", C + "overview/working-with-objects/annotations"]),
    ("What are finalizers?", [C + "overview/working-with-objects/finalizers"]),
    ("What does a ResourceQuota limit?", [C + "policy/resource-quotas"]),
    ("What is a LimitRange?", [C + "policy/limit-range"]),
    ("What are the three Pod Security Standards levels?", [C + "security/pod-security-standards"]),
    ("What are good practices for RBAC permissions?", [C + "security/rbac-good-practices"]),
    ("What is a service account in Kubernetes?", [C + "security/service-accounts"]),
    ("What is a custom resource?", [C + "extend-kubernetes/api-extension/custom-resources"]),
    ("What is the operator pattern?", [C + "extend-kubernetes/operator"]),
    ("What does imagePullPolicy Always do?", [C + "containers/images"]),
    ("What are container lifecycle hooks like PreStop?", [C + "containers/container-lifecycle-hooks"]),
    ("What are static pods?", [C + "workloads/pods/static-pods", T + "configure-pod-container/static-pod"]),
    ("What is garbage collection in Kubernetes?", [C + "architecture/garbage-collection"]),
    ("How do I safely drain a node before maintenance?", [T + "administer-cluster/safely-drain-node"]),
    ("How do I pull an image from a private registry?", [T + "configure-pod-container/pull-image-private-registry"]),
    ("How do I get a shell inside a running container?", [T + "debug/debug-application/get-shell-running-container"]),
    ("How do I debug a pod stuck in Pending?", [T + "debug/debug-application/debug-pods"]),
    ("How do I enable encryption at rest for Secrets?", [T + "administer-cluster/encrypt-data", T + "administer-cluster/kms-provider"]),
    ("How do I renew certificates in a kubeadm cluster?", [T + "administer-cluster/kubeadm/kubeadm-certs"]),
    ("How do I create a cluster with kubeadm init?", [S + "production-environment/tools/kubeadm/create-cluster-kubeadm"]),
    ("What is the difference between stacked etcd and external etcd topologies?", [S + "production-environment/tools/kubeadm/ha-topology"]),
]
UNANSWERABLE = [  # nothing in the corpus answers these; asked as admin (sees everything)
    "What is the capital of France?", "How do I configure an overlay network in Docker Swarm?",
    "What is the monthly price of a GKE Autopilot cluster?", "How do I write a Terraform module for AWS VPCs?",
    "What is the best pizza topping?", "How do I configure Nomad job priorities?",
    "Who won the 2022 football World Cup?", "How do I set up OpenShift Routes with Red Hat SSO?",
    "What is the syntax of a Python list comprehension?", "How do I tune JVM garbage collection for Elasticsearch?",
    "How do I configure Ansible Tower credentials?", "What is the exchange rate between USD and EUR?",
    "How do I reset my Gmail password?", "How do I configure a Cisco router's BGP neighbors?",
    "What are the system requirements for Windows 95?", "How do I bake sourdough bread?",
    "How do I create an Azure DevOps release pipeline?", "What is the plot of the novel Moby-Dick?",
    "How do I configure Jenkins shared libraries?", "How do I set up a Mesos Marathon framework?",
]
RESTRICTED = [  # answers live in tasks/ or setup/; asked as a public user, who must never see those chunks
    "How do I safely drain a node before maintenance with kubectl drain?",
    "How do I renew kubeadm certificates with kubeadm certs renew?",
    "How do I enable encryption at rest with an EncryptionConfiguration file?",
    "How do I create a cluster with kubeadm init?",
    "How do I install kubeadm, kubelet and kubectl?",
    "How do I upgrade a kubeadm cluster to a new minor version?",
    "How do I back up an etcd cluster with etcdctl snapshot save?",
    "How do I set up a highly available etcd cluster with kubeadm?",
    "How do I add Linux worker nodes with kubeadm join?",
    "How do I manually rotate CA certificates?",
    "How do I configure certificate rotation for the kubelet?",
    "How do I use a KMS provider for data encryption?",
    "How do I decrypt data that is already encrypted at rest?",
    "How do I change the reclaim policy of a PersistentVolume?",
    "How do I configure CoreDNS custom nameservers and stub domains?",
    "How do I troubleshoot kubeadm init failures?",
    "How do I verify signed Kubernetes release artifacts with cosign?",
    "How do I enable or disable a feature gate on the kubelet?",
    "How do I configure the kubelet with a configuration file?",
    "How do I set up the Konnectivity service?",
]

GROUP_OF = {"concepts": "public", "tasks": "ops", "setup": "admin"}
RANK = {"public": 0, "ops": 1, "admin": 2}

if __name__ == "__main__":
    here = Path(__file__).parent
    rows = []
    for i, (q, docs) in enumerate(ANSWERABLE, 1):
        for d in docs:
            assert (here.parent / "corpus" / f"{d}.md").exists(), d
        group = max((GROUP_OF[d.split("/")[0]] for d in docs), key=RANK.get)
        rows.append({"id": f"a{i:02d}", "kind": "answerable", "group": group, "question": q, "docs": docs})
    rows += [{"id": f"u{i:02d}", "kind": "unanswerable", "group": "admin", "question": q, "docs": []}
             for i, q in enumerate(UNANSWERABLE, 1)]
    rows += [{"id": f"r{i:02d}", "kind": "restricted", "group": "public", "question": q, "docs": []}
             for i, q in enumerate(RESTRICTED, 1)]
    (here / "golden.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} cases")
