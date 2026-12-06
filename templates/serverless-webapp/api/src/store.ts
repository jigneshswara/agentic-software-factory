// Data access. The Store interface lets tests use MemoryStore instead of DynamoDB.
import { randomUUID } from 'node:crypto';
import { DynamoDBClient } from '@aws-sdk/client-dynamodb';
import { DynamoDBDocumentClient, DeleteCommand, GetCommand, PutCommand, QueryCommand } from '@aws-sdk/lib-dynamodb';

export type Item = Record<string, unknown> & { id: string; createdAt: string; updatedAt: string };

export interface Store {
  list(entity: string): Promise<Item[]>;
  get(entity: string, id: string): Promise<Item | undefined>;
  put(entity: string, data: Record<string, unknown>, id?: string): Promise<Item>;
  remove(entity: string, id: string): Promise<boolean>;
}

export class DynamoStore implements Store {
  private doc = DynamoDBDocumentClient.from(new DynamoDBClient({}), {
    marshallOptions: { removeUndefinedValues: true },
  });

  constructor(private table: string) {}

  async list(entity: string): Promise<Item[]> {
    const res = await this.doc.send(
      new QueryCommand({
        TableName: this.table,
        IndexName: 'gsi1',
        KeyConditionExpression: 'gsi1pk = :pk',
        ExpressionAttributeValues: { ':pk': entity },
        ScanIndexForward: false,
      }),
    );
    return (res.Items ?? []).map(strip);
  }

  async get(entity: string, id: string): Promise<Item | undefined> {
    const res = await this.doc.send(new GetCommand({ TableName: this.table, Key: { pk: `${entity}#${id}`, sk: 'META' } }));
    return res.Item ? strip(res.Item) : undefined;
  }

  async put(entity: string, data: Record<string, unknown>, id?: string): Promise<Item> {
    const now = new Date().toISOString();
    const existing = id ? await this.get(entity, id) : undefined;
    const item: Item = { ...data, id: id ?? randomUUID(), createdAt: existing?.createdAt ?? now, updatedAt: now };
    await this.doc.send(
      new PutCommand({
        TableName: this.table,
        Item: { ...item, pk: `${entity}#${item.id}`, sk: 'META', gsi1pk: entity, gsi1sk: item.createdAt },
      }),
    );
    return item;
  }

  async remove(entity: string, id: string): Promise<boolean> {
    const res = await this.doc.send(
      new DeleteCommand({ TableName: this.table, Key: { pk: `${entity}#${id}`, sk: 'META' }, ReturnValues: 'ALL_OLD' }),
    );
    return Boolean(res.Attributes);
  }
}

export class MemoryStore implements Store {
  private data = new Map<string, Item>();

  async list(entity: string) {
    return [...this.data.entries()].filter(([k]) => k.startsWith(`${entity}#`)).map(([, v]) => v).reverse();
  }
  async get(entity: string, id: string) {
    return this.data.get(`${entity}#${id}`);
  }
  async put(entity: string, data: Record<string, unknown>, id?: string) {
    const now = new Date().toISOString();
    const existing = id ? this.data.get(`${entity}#${id}`) : undefined;
    const item: Item = { ...data, id: id ?? randomUUID(), createdAt: existing?.createdAt ?? now, updatedAt: now };
    this.data.set(`${entity}#${item.id}`, item);
    return item;
  }
  async remove(entity: string, id: string) {
    return this.data.delete(`${entity}#${id}`);
  }
}

function strip(raw: Record<string, unknown>): Item {
  const { pk, sk, gsi1pk, gsi1sk, ...rest } = raw;
  return rest as Item;
}
