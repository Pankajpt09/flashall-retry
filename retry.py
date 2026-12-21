import os, sys, time
import oci

config = {
    "user": os.environ["OCI_USER_OCID"],
    "tenancy": os.environ["OCI_TENANCY_OCID"],
    "fingerprint": os.environ["OCI_FINGERPRINT"],
    "key_content": os.environ["OCI_PRIVATE_KEY"],
    "region": os.environ.get("OCI_REGION", "ap-mumbai-1"),
}
compute = oci.core.ComputeClient(config)
identity = oci.identity.IdentityClient(config)
tenancy = config["tenancy"]
ad = identity.list_availability_domains(compartment_id=tenancy).data[0].name
images = compute.list_images(
    compartment_id=tenancy, operating_system="Canonical Ubuntu",
    operating_system_version="24.04", shape="VM.Standard.A1.Flex",
    sort_by="TIMECREATED", sort_order="DESC",
).data

for attempt in range(1, 701):  # ~5h50m, every 30 seconds
    instances = compute.list_instances(compartment_id=tenancy).data
    for inst in instances:
        if inst.display_name == "flashall" and inst.lifecycle_state not in ("TERMINATED", "TERMINATING"):
            print(f"Server already exists: {inst.id} state={inst.lifecycle_state}", flush=True)
            sys.exit(0)
    details = oci.core.models.LaunchInstanceDetails(
        compartment_id=tenancy, availability_domain=ad, display_name="flashall",
        shape="VM.Standard.A1.Flex",
        shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=1, memory_in_gbs=6),
        source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=images[0].id),
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=os.environ["OCI_SUBNET_OCID"], assign_public_ip=True,
            display_name="flashall-vnic"),
        metadata={"ssh_authorized_keys": os.environ["SSH_PUBLIC_KEY"]},
    )
    try:
        inst = compute.launch_instance(details).data
        print(f"SUCCESS server creating: {inst.id}", flush=True)
        sys.exit(0)
    except oci.exceptions.ServiceError as e:
        msg = (e.message or "").lower()
        if "capacity" in msg or e.status in (429, 500):
            print(f"Attempt {attempt}: No capacity yet ({e.status})", flush=True)
        else:
            print(f"Error {e.status}: {e.message}", flush=True)
            sys.exit(1)
    time.sleep(30)
print("Loop finished, next scheduled run will continue", flush=True)
