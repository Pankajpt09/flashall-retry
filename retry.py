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

# Auto-speed version: no manual tuning needed.
# 500 = real try, server full  -> keep speed, slowly come back to 60s
# 429 = Oracle said "too fast" -> wait longer next time (up to 180s)
wait = 60
deadline = time.time() + 5 * 3600 + 45 * 60  # stop before GitHub's 6h limit
attempt = 0

while time.time() < deadline:
    attempt += 1

    # Check for an existing server only every 10 attempts.
    # Checking every time doubles the API calls and helps trigger 429.
    if attempt == 1 or attempt % 10 == 0:
        try:
            instances = compute.list_instances(compartment_id=tenancy).data
            for inst in instances:
                if inst.display_name == "flashall" and inst.lifecycle_state not in ("TERMINATED", "TERMINATING"):
                    print(f"Server already exists: {inst.id} state={inst.lifecycle_state}", flush=True)
                    sys.exit(0)
        except oci.exceptions.ServiceError as e:
            print(f"Attempt {attempt}: check failed ({e.status}), waiting {wait}s", flush=True)
            time.sleep(min(wait, max(0, deadline - time.time())))
            continue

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
        if e.status == 429:
            wait = min(wait + 30, 180)
            sleep_for = wait
            print(f"Attempt {attempt}: No capacity yet (429) - too fast, next wait {sleep_for}s", flush=True)
        elif "capacity" in msg or e.status == 500:
            sleep_for = wait
            print(f"Attempt {attempt}: No capacity yet ({e.status}) - real try, next wait {sleep_for}s", flush=True)
            wait = max(60, wait - 15)
        else:
            print(f"Error {e.status}: {e.message}", flush=True)
            sys.exit(1)

    remaining = deadline - time.time()
    if remaining <= 0:
        break
    time.sleep(min(sleep_for, remaining))

print("Loop finished, next scheduled run will continue", flush=True)
