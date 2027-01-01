# kwtSMS for Microsoft Entra ID sign-in codes

Send Microsoft Entra ID SMS sign-in codes (multifactor authentication and self-service password reset) through your kwtSMS account. This is kwtSMS's provider integration for Microsoft's [Bring Your Own Telephony (BYOT)](docs/Set%20up%20SMS%20and%20voice%20with%20your%20own%20telephony%20provider%20by%20using%20APIs%20-%20BYOT.md) framework. It runs as an Azure Function in your own Azure subscription.

> **Status: first release.** Tested with a real Microsoft Entra ID sign-in in December 2026. Download the package from the [release page](https://github.com/kwtsms/kwtsms-entra/releases/tag/epp-packages-6-1-python) and compare its checksum with the one below before you deploy it.

| Value | |
| --- | --- |
| Provider ID | `kwtsms` |
| Runtime | `python` |
| Channels | SMS only (kwtSMS does not send voice calls) |
| Endpoint route | `global` and `eu`. Setup picks the route from your directory; both use the same kwtSMS API address, hosted in the United States |
| Repository | `kwtsms/kwtsms-entra` |
| Package | [`released-package.zip`](https://github.com/kwtsms/kwtsms-entra/releases/download/epp-packages-6-1-python/released-package.zip), Python, version 6.1 ([release page](https://github.com/kwtsms/kwtsms-entra/releases/tag/epp-packages-6-1-python)) |
| Source version (`$revision`) | `7de6dfe533c3835c11c26f0de13aa2fff04a2071` |
| SHA-256 checksum | `1fe7e47db19f1b860ede9f471a76bb7c92783019e941a2972aba28366059186d` |

## How it works

Microsoft Entra ID sends an encrypted request to the Function in your subscription. The Function decrypts it and calls the kwtSMS API (`https://www.kwtsms.com/API/send/`) with your API username, API password and Sender ID. Microsoft Entra ID then gets a success answer once kwtSMS has accepted the message. Acceptance is not proof of delivery; check delivery in your kwtSMS account.

## Before you start

1. **A kwtSMS account with API access.** Go to Request API access in your account, then open the API Information page for your API username and API password. Use these, not your website login or mobile number.
2. **A private Transactional Sender ID.** Sign-in codes need your own Sender ID, approved as Transactional. Do not use the shared `KWT-SMS` Sender ID: it is for testing only, delivery takes 120 seconds or more, and blacklisted or Virgin numbers do not receive it. Approval takes time, so request it first.
3. **Coverage for every country your users sign in from.** Numbers in a country that is not active on your account are refused. Ask kwtSMS support to add countries.
4. **Credits.** Every code uses credits. A code in English uses 1 credit per message. Arabic text uses 70-character pages, so a longer Arabic message can use 2 credits. Set up a low-balance alert or recharge in time: when credits run out, SMS sign-in stops.
5. **The Microsoft side.** You need a Microsoft Entra workforce tenant, an Azure subscription with a payment method, Azure Cloud Shell (PowerShell), and the roles in [Roles for the person who runs setup](#roles-for-the-person-who-runs-setup).
6. **A second sign-in method.** Keep Microsoft Authenticator, passkeys (FIDO2) or a Temporary Access Pass enabled for your users. If kwtSMS or the Function cannot be reached, users can still sign in.
7. **Kuwait numbers.** In our test Microsoft refused a Kuwait (+965) number when the user added it on the Security info page, but sign-in codes to the same number worked after an administrator added it: Microsoft Entra admin center > **Users** > the user > **Authentication methods** > **Add authentication method** > **Phone number** (role: **Authentication Administrator**). Microsoft lists Kuwait among the regions that may need an [opt-in](https://learn.microsoft.com/entra/identity/authentication/concept-mfa-regional-opt-in) by support request.
8. **Azure region.** Some regions do not accept new customers (West Europe refused in our test, Sweden Central worked). If setup reports `locationineligible`, run it again with another region.

We recommend a separate kwtSMS account for Entra sign-in codes with only the credits it needs. Anyone who can read these Key Vault secrets can send SMS from that account.

## Roles for the person who runs setup

| Where | Role | Needed for | Remove it |
| --- | --- | --- | --- |
| Azure subscription | **Owner**, or **Contributor** plus **Role Based Access Control Administrator** | Creates the Azure resources and gives the Function its own access | After setup and the test |
| Microsoft Entra ID | **Privileged Role Administrator** | Gives Microsoft's phone provider application the permission it needs | After setup |
| Microsoft Entra ID | **Authentication Policy Administrator** | Turns SMS on and points it to your Function | After the last policy change |

- **Contributor alone is not enough.** Setup gives access roles to the Function and to you, and Contributor cannot do that.
- To add the subscription role: Azure portal > **Subscriptions** > your subscription > **Access control (IAM)** > **Add role assignment**. Role Based Access Control Administrator is under **Privileged administrator roles**. On the **Conditions** tab, choose **Allow user to assign all roles except privileged administrator roles**.
- The person must also be allowed to create an app registration, or use one that already exists. Creating a separate test user needs **User Administrator**.
- To see your roles before you start, run `az role assignment list --assignee <your-object-id> --all --query "[].roleDefinitionName" --output tsv`.
- Remove only the roles of the person. Do not remove the roles of the Function: it needs them to read your kwtSMS login and to work.
- Setup also gives the person two roles on the new Key Vault: Key Vault Certificates Officer and Key Vault Secrets Officer. Whoever changes the kwtSMS API password later needs Key Vault Secrets Officer. If this person does not maintain the password, remove that role too: it can read the kwtSMS login.

## Costs

- **Azure:** the Function, Key Vault and storage are billed to your subscription. See Microsoft's [cost calculator](docs/COST-CALCULATOR.md). An always-ready instance avoids slow first requests and is billed while it runs.
- **kwtSMS:** credits per message, as above. The integration itself is free.

## Set it up

1. Run Microsoft's setup script in Azure Cloud Shell as described in [Step 2: Deploy the integration](docs/Set%20up%20SMS%20and%20voice%20with%20your%20own%20telephony%20provider%20by%20using%20APIs%20-%20BYOT.md#step-2-deploy-the-integration). Use these values:
   - `$repository = 'kwtsms/kwtsms-entra'`
   - `$revision`: the source version in the table above. `-PackagePath`: `https://github.com/kwtsms/kwtsms-entra/releases/download/epp-packages-6-1-python/released-package.zip`. Use the Python package only: the JavaScript and .NET packages do not contain kwtSMS.
   - `-Provider 'kwtsms' -Language 'python'`
2. Microsoft recommends the Azure region closest to your tenant's Microsoft Entra region, and the Flex Consumption plan with one always-ready instance. The kwtSMS API is hosted in the United States and the Function waits at most 2.5 seconds for it.
3. Setup asks for two settings:

   | Setting | Value |
   | --- | --- |
   | `KWTSMS_SENDER_ID` | Your Transactional Sender ID, exactly as registered (case-sensitive, up to 11 characters) |
   | `KWTSMS_TEST_MODE` | `0` for real sign-in codes. `1` only for a first trial (see below) |

4. Put your kwtSMS login in Key Vault. Setup creates two disabled placeholder secrets. In the Azure portal, go to **Key Vault** > **Secrets**, and for each secret select **New Version**, paste the value and keep it **enabled**:

   | Secret name | Value |
   | --- | --- |
   | `kwtsms-api-username` | Your kwtSMS API username |
   | `kwtsms-api-password` | Your kwtSMS API password |

   When you change the API password in kwtSMS, add a new version of `kwtsms-api-password` the same day.
5. **IP lock.** If your kwtSMS account allows API calls only from listed IP addresses, the Function's outbound IP addresses must be on that list. Azure's shared outbound addresses can change, so give the Function a fixed outbound IP (a NAT gateway) and list that one address. Otherwise keep the IP lock off, and then you must use a separate kwtSMS account with a low balance for this Function.
6. Continue with Microsoft's [Step 4: Update the authentication method policy](docs/Set%20up%20SMS%20and%20voice%20with%20your%20own%20telephony%20provider%20by%20using%20APIs%20-%20BYOT.md#step-4-update-the-authentication-method-policy) and [Step 5: Test the integration](docs/Set%20up%20SMS%20and%20voice%20with%20your%20own%20telephony%20provider%20by%20using%20APIs%20-%20BYOT.md#step-5-test-the-integration). Start in evaluation mode, then move one test user to production.

## Test mode

`KWTSMS_TEST_MODE=1` sends the message to the Queue of your kwtSMS account and never delivers it. Microsoft Entra ID still gets a success answer, so **your users will never receive a code**. Use it only to see the message arrive in your Queue, then delete it there (this returns the credits) and set `KWTSMS_TEST_MODE` to `0`. The Function writes a warning event (`provider_test_mode`) for every test message.

## What the Function answers

| kwtSMS answer | Function answer | What to do |
| --- | --- | --- |
| Accepted (`OK` with a message ID) | 200 | Nothing. Check delivery in your kwtSMS account if a user did not get the code |
| Wrong API username or password (ERR003), API off (ERR001, ERR004), IP not allowed (ERR024) | 400 | Check the Key Vault secrets, API access and the IP lock |
| Invalid number (ERR025), country not active (ERR026) | 400 | Check the user's phone number; ask kwtSMS support to add the country |
| No or low balance (ERR010, ERR011) | 400 | Recharge credits |
| Same number again too soon (ERR028), Queue full (ERR013), daily international limit (ERR035) | 429 | Wait and try again. A quick Resend can hit ERR028 |
| Message refused as spam or bad language (ERR031, ERR032) | 422 | Contact kwtSMS support |
| No answer within 2.5 seconds | 504 | The message may still have been accepted; a retry can send a second code |
| Missing or invalid `KWTSMS_SENDER_ID` or `KWTSMS_TEST_MODE` | 502 | Fix the Function app setting |
| A voice call request | 400 | Turn off the voice method for kwtSMS: kwtSMS sends SMS only |

Full error list: [kwtSMS API documentation](https://www.kwtsms.com/api-documentation.html).

## Privacy and security

- The phone number and the message with the code go from your Function to the kwtSMS API in the United States, over HTTPS. This is also true for a directory on the `eu` route: the name of the route is not a promise that data stays in Europe. Check that this fits your data rules before you deploy.
- The Function never writes phone numbers, codes, your API login or kwtSMS answers to its logs.
- The integration does not limit how many codes are sent. To limit cost from abuse, keep only the countries you need active on your kwtSMS account.

## Support

- kwtSMS account, Sender ID, credits, coverage and delivery: kwtSMS support at [support@kwtsms.com](mailto:support@kwtsms.com). Include the time, the user's country and the message ID if you have it.
- This integration's code: open an issue in this repository.
- Azure, the Function or Microsoft Entra ID setup: Microsoft support.
