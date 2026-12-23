import { Collection, Db, MongoClient, ObjectId } from "mongodb";
import { getMongoDbName, getMongoUri } from "./env";

declare global {
  // eslint-disable-next-line no-var
  var _mongoClientPromise: Promise<MongoClient> | undefined;
}

function getClientPromise(): Promise<MongoClient> {
  if (!global._mongoClientPromise) {
    const uri = getMongoUri();
    const client = new MongoClient(uri, { serverSelectionTimeoutMS: 5000 });
    global._mongoClientPromise = client.connect();
  }
  return global._mongoClientPromise;
}

export async function getDb(): Promise<Db> {
  const client = await getClientPromise();
  return client.db(getMongoDbName());
}

export async function getCollections() {
  const db = await getDb();
  return {
    db,
    documents: db.collection("documents") as Collection,
    jobs: db.collection("jobs") as Collection,
    invoices: db.collection("invoices") as Collection,
    crossVerifications: db.collection("crossVerifications") as Collection,
    embeddings: db.collection("embeddings") as Collection,
  };
}

export function toObjectId(id: string): ObjectId | null {
  try {
    return ObjectId.isValid(id) ? new ObjectId(id) : null;
  } catch {
    return null;
  }
}
